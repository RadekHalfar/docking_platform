"""
Workflow Orchestrator

Coordinates execution of molecular docking workflow across MCP services: runs a step table
(``step_table.DEFAULT_STEPS``) over a Job, one row at a time, through one loop.
"""
import copy
import json
import logging
import shutil
import threading
import time
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Union

from common.file_utils import DEFAULT_MAX_LIGAND_FILES
from common.job_log import append_job_log
from common.path_utils import to_container_path
from common.tool_port import ToolRefusedError, ToolReplyError, ToolServices
from common.utils import ensure_shared_directory
from services.llm_orchestrator.job_comparator import preparation_of_job
from services.llm_orchestrator.job_run import held_run
from services.llm_orchestrator.ligand_inputs import (  # noqa: F401  (re-exported: tests import them from here)
    LigandAllocation,
    allocate_ligand_inputs,
    distinct_ligand_ids,
    downloaded_per_copy,
)
from services.llm_orchestrator.step_outcome import RunVerdict, interpret_step, run_outcome
from services.llm_orchestrator.step_table import (  # noqa: F401  (the helpers are re-exported: tests import them from here)
    DEFAULT_STEPS,
    Step,
    StepContext,
    StepIncomplete,
    check_services_list,
    dock_summary,
    docking_timeout_seconds,
    prepared_per_copy,
)
from services.llm_orchestrator.workflow_results import earlier_steps, merge_results, results_path
from services.llm_orchestrator.workflow_state_manager import RunStatus, WorkflowStateManager

logger = logging.getLogger(__name__)


def _job_log(job_dir: Path, level: str, message: str) -> None:
    """One job.log line. job.log is a log: a line that cannot be written (a
    busy lock, a full disk) is logged here and the run goes on, as a
    Revision's line is (``WorkflowStateManager._commit_revision``); raising
    would end the run before its results and its end are recorded."""
    try:
        append_job_log(job_dir, level, message)
    except OSError as exc:
        logger.warning("job.log line not written (%s): %s", exc, message)

# Verbosity levels (match nlp_orchestrator.py)
VERBOSITY_LOW = 0       # Minimal output (step summaries only)
VERBOSITY_NORMAL = 1    # Normal output (current behavior)
VERBOSITY_MCP_DEMO = 2  # Full MCP demonstration mode (show JSON-RPC messages)


@dataclass
class _Run:
    """One execute_workflow call's moving parts, shared by the loop's duties."""

    job_dir: Path
    services: Sequence[str]
    params: Dict[str, Any]
    results: Dict[str, Any]
    state_manager: Optional[WorkflowStateManager]
    recorder: Optional[WorkflowStateManager]
    cancel_event: Optional[threading.Event]
    run_number: Optional[int] = None
    cancelled: bool = False


class WorkflowOrchestrator:
    """Orchestrates workflow execution across MCP services."""

    def __init__(
        self,
        output_base: str = "./orchestrator_output",
        *,
        tools: ToolServices,
        verbosity: int = VERBOSITY_NORMAL,
        on_message: Callable[[str], None] = print,
        steps: Sequence[Step] = DEFAULT_STEPS,
        ligand_folder_roots: Optional[Sequence[Union[str, Path]]] = None,
        max_ligand_files: int = DEFAULT_MAX_LIGAND_FILES,
    ):
        """
        Initialize orchestrator.

        Args:
            output_base: Base directory for workflow outputs
            tools: The four Tool services (the tool-call port), built by the composition root:
                ``HttpToolServices`` in production, ``FakeToolServices`` offline
            verbosity: Verbosity level (VERBOSITY_LOW, VERBOSITY_NORMAL, VERBOSITY_MCP_DEMO)
            on_message: Where step-level messages (see ``_step_print``) and the
                MCP-demo blocks go. The CLI keeps ``print``; the GUI's ``OrchestratorBridge``
                passes its run's own log queue, so concurrent runs in one
                process never share a stream.
            steps: The step table run by ``execute_workflow``, in order.
            ligand_folder_roots: Where a Ligand folder may lie (``None``: the output base only;
                a composition root passes ``common.config.load_ligand_folder_roots``).
            max_ligand_files: The most ligand files a Ligand folder may hold.
        """
        self.output_base = Path(output_base).resolve()
        ensure_shared_directory(self.output_base)
        # The base directory for path conversion
        self.workspace_root = Path.cwd().resolve()
        self.verbosity = verbosity
        self._on_message = on_message
        self.tools = tools
        self.steps: Sequence[Step] = tuple(steps)
        self.ligand_folder_roots = tuple(
            Path(root) for root in (ligand_folder_roots if ligand_folder_roots is not None else [self.output_base])
        )
        self.max_ligand_files = max_ligand_files
        # The running Workflow's state (what later Steps read), saved in each checkpoint.
        self.workflow_state: Dict[str, Any] = {}
        self.current_job_id: Optional[str] = None

    def _step_print(self, message: str) -> None:
        """Send a step-level message to *on_message* (stdout by default) and
        always record it via the logger."""
        logger.info(message)
        if self.verbosity in (VERBOSITY_LOW, VERBOSITY_MCP_DEMO):
            self._on_message(message)

    def check_services_health(self) -> Dict[str, bool]:
        """Whether each of the four Tool services answers its health check."""
        return self.tools.healthy()

    def call_tool(self, service: str, tool: str, arguments: Dict[str, Any], timeout: float = 300) -> Dict[str, Any]:
        """Call *tool* on *service* through the tool-call port and return its reply object.

        Around the call: a log line, a ``job.log`` line when a Job is running (completed, or failed
        with the reason), and in MCP-demo mode one block for the request (service, Tool,
        arguments) and one for the reply (its result, or the service's error; none when there is no
        usable reply). The port's errors reach the caller unchanged.
        """
        logger.info(f"Calling {tool} on {service}")
        # Only log arguments in normal verbosity (not in MCP demo mode where we already show them)
        if self.verbosity != VERBOSITY_MCP_DEMO:
            logger.debug(f"Arguments: {json.dumps(arguments, indent=2)}")

        # One message per block: the blocks of concurrent runs cannot mix.
        def _demo_block(title: str, label: str, message: Any, before: str = "", after: str = "") -> None:
            if self.verbosity == VERBOSITY_MCP_DEMO:
                dots = "." * 80
                body = json.dumps(message, indent=2)
                self._on_message(f"{before}{dots}\n{title}\n{dots}\n\n{label}:\n{body}\n{'─' * 80}{after}")

        # No current_job_id (e.g. a call made outside execute_workflow()) has
        # nowhere well-defined to log to -- skip rather than fall back to a
        # shared "unknown_job" directory that would interleave lines from
        # unrelated calls.
        job_dir = self.output_base / self.current_job_id if self.current_job_id else None
        call_start = time.time()
        _demo_block(f"📡 MCP Client → Server ({service})", "Tool call",
                    {"service": service, "tool": tool, "arguments": arguments}, before="\n")
        try:
            result = self.tools.call(service, tool, arguments, timeout=timeout)
            if not isinstance(result, dict):
                raise ToolReplyError(service=service, tool=tool,
                                     message=f"{tool} on {service} answered with no object")
        except Exception as e:
            if isinstance(e, ToolRefusedError):
                # The service answered: its error is the reply.
                _demo_block(f"📡 MCP Server ({service}) → Client", "Error",
                            {"code": e.code, "message": e.message}, after="\n")
            logger.error(str(e))
            if job_dir is not None:
                _job_log(
                    job_dir, "ERROR",
                    f"MCP call failed: {tool} @ {service} "
                    f"(after {time.time() - call_start:.1f}s): {e}",
                )
            raise
        _demo_block(f"📡 MCP Server ({service}) → Client", "Result", result, after="\n")

        if job_dir is not None:
            _job_log(
                job_dir, "INFO",
                f"MCP call: {tool} @ {service} completed in {time.time() - call_start:.1f}s",
            )
        return result

    def _copy_local_input(self, source_path: str, dest_dir: Path) -> str:
        """Copy a user-supplied local file into the job's downloads dir and return its container path."""
        src = Path(source_path)
        if not src.is_file():
            raise RuntimeError(f"Local input file not found: {source_path}")
        dest = dest_dir / src.name
        shutil.copy(src, dest)
        return self.normalize_path(str(dest))

    def _copy_allocated(self, allocations: Sequence[LigandAllocation]) -> List[str]:
        """Copy each local allocation to its destination; downloads stay where they are."""
        paths: List[str] = []
        copied: set = set()
        for allocation in allocations:
            if Path(allocation.source) == allocation.destination:
                paths.append(allocation.source)
                continue
            if allocation.destination not in copied:
                src = Path(allocation.source)
                if not src.is_file():
                    raise RuntimeError(f"Local input file not found: {allocation.source}")
                shutil.copy(src, allocation.destination)
                copied.add(allocation.destination)
            paths.append(self.normalize_path(str(allocation.destination)))
        return paths

    def normalize_path(self, path: str) -> str:
        """
        Convert path to Docker container-compatible format.
        
        Converts absolute Windows paths to container mount paths:
        - C:/Users/.../docking-system/orchestrator_output/... -> /app/orchestrator_output/...
        - C:/Users/.../docking-system/demo_output/... -> /app/demo_output/...
        """
        return to_container_path(path=path, workspace_root=self.workspace_root, container_root="/app")
    
    def execute_workflow(
        self,
        workflow: Dict[str, Any],
        job_id: Optional[str] = None,
        state_manager: Optional[WorkflowStateManager] = None,
        job_name: str = "",
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        """Run the Steps *workflow* lists (``services``) over a Job, with its ``parameters``.

        Args:
            workflow: Validated workflow dictionary
            job_id: Optional job identifier
            state_manager: Optional persistence manager used for checkpointing
            job_name: Optional user-supplied display label for the job
            cancel_event: Optional cooperative-cancellation flag (the GUI's Stop), checked once
                before each Step: a Step's own Tool call runs to completion, and the Stop only
                keeps the next Step from starting. The dock Step is the exception: a Stop writes
                a flag file that moldina-runner polls mid-run (common/docking_stop.py), and a
                stopped dock cancels the run. ``None`` (every CLI caller) never cancels.

        Returns:
            The run's results, merged with the Job's earlier ones as written to
            ``workflow_results.json``.

        Raises:
            ServicesListError: before anything runs or changes, for a services list the step
                table cannot run without leaving an earlier result stale (``check_services_list``).
            JobAlreadyRunning: before anything is recorded or called, when another live run
                (another thread, tab or process) holds the Job (``job_run.held_run``).
        """
        job_id = job_id or f"job_{int(time.time())}"
        services = list(workflow.get("services", []))
        job_dir = self.output_base / job_id
        # Checked before the lock, so a refused list creates no Job folder. A run that ends in
        # between can add an earlier result this check did not see: check again inside the lock
        # if a Job is ever left with a stale later result.
        check_services_list(services, earlier_steps(job_dir), self.steps)
        with held_run(job_dir):
            return self._execute_held(workflow, job_id, services, state_manager, job_name, cancel_event)

    def _execute_held(
        self,
        workflow: Dict[str, Any],
        job_id: str,
        services: List[str],
        state_manager: Optional[WorkflowStateManager],
        job_name: str,
        cancel_event: Optional[threading.Event],
    ) -> Dict[str, Any]:
        """:meth:`execute_workflow` once the Job's run lock is held."""
        self.workflow_state = {}
        self.current_job_id = job_id
        job_dir = self.output_base / job_id
        run = _Run(
            job_dir=job_dir, services=services, params=workflow.get("parameters", {}),
            results={"job_id": self.current_job_id, "job_name": job_name or "",
                     "services_executed": [], "results": {}, "errors": []},
            state_manager=state_manager, cancel_event=cancel_event,
            # The run record needs a Job's Revision history to refer to.
            recorder=state_manager,
        )
        results = run.results
        logger.info(f"Starting workflow execution: {self.current_job_id}")
        logger.info(f"Services to execute: {services}")
        workflow_start = time.time()
        _job_log(job_dir, "INFO", f"Starting workflow execution: job_id={self.current_job_id} "
                                        f"job_name={job_name or '(none)'} services={services}")
        try:
            # First, so a run that cannot be recorded does not run: its Steps
            # would replace files the record says another run produced.
            if run.recorder is not None:
                run.run_number = run.recorder.begin_run(services)
            self._run_steps(run)
            self._announce_end(run)
        except Exception as e:
            logger.error(f"Workflow execution failed: {e}")
            results["status"] = RunStatus.FAILED
            results["errors"].append(str(e))
            _job_log(job_dir, "ERROR", traceback.format_exc())
        _job_log(job_dir, "INFO", f"Workflow finished: job_id={self.current_job_id} "
                                        f"status={results['status']} elapsed={time.time() - workflow_start:.1f}s")

        if run.recorder is not None and run.run_number is None and results_path(job_dir).exists():
            # The run could not be recorded, so it ran nothing: what an
            # earlier run produced is still the Job's result.
            return results
        own_steps = list(results["services_executed"])
        try:
            results = merge_results(job_dir, results, services, [row.name for row in self.steps])
            logger.info(f"Results saved to: {results_path(job_dir)}")
        except OSError as e:
            logger.error("Failed to save results to %s: %s", results_path(job_dir), e)
            return results
        # Only once the results are on disk. Otherwise, or if this write
        # fails, the run stays "running" and the save gate refuses it.
        if run.recorder is not None and run.run_number is not None:
            preparation = preparation_of_job(job_dir) or {}
            try:
                run.recorder.end_run(run.run_number, results["status"], own_steps, {
                    "receptor": preparation.get("version"),
                    "ligand": preparation.get("ligand", {}).get("version"),
                })
            except (OSError, ValueError) as e:
                logger.error("Job %s: could not record the end of run %s: %s", self.current_job_id, run.run_number, e)
        return results

    def _run_steps(self, run: _Run) -> None:
        """Run each listed row of the table in order, with the duties every Step shares: the Stop
        guard, the reload, the header, the report, the job-log line, the checkpoint and the
        recording of its result. A failing Step raises; a stopped one cancels the run."""
        scratch: Dict[str, Any] = {}
        for step in self.steps:
            if step.name not in run.services:
                continue
            if step.before_guard is not None and not run.cancelled:
                step.before_guard(self._context(run, scratch))
            if self._stop_requested(run):
                continue
            self._reload(run)
            context = self._context(run, scratch)
            started = time.time()
            if step.title:
                self._step_print(f"\n{step.title}...")
                if self.verbosity == VERBOSITY_NORMAL:
                    logger.info("\n" + "=" * 80 + f"\n{step.title}\n" + "=" * 80)
            try:
                result = step.run(context)
            except StepIncomplete as incomplete:
                run.results["results"][step.name] = incomplete.result
                if not incomplete.stopped:
                    raise
                run.cancelled = True
                self._step_print(incomplete.message)
                self._log_step_done(run, step.name, started, incomplete.log_detail)
                continue
            run.results["results"][step.name] = result
            run.results["services_executed"].append(step.name)
            summary = context.summary or f"{step.name} completed"
            self._report(step.name, result, summary, run.job_dir)
            if self.verbosity == VERBOSITY_NORMAL:
                logger.info(f"\u2705 {summary}")
            self._log_step_done(run, step.name, started, context.log_detail or summary)
            if run.state_manager:
                run.state_manager.save_execution_state_checkpoint(self.workflow_state, step=step.name)

    def _context(self, run: _Run, scratch: Dict[str, Any]) -> StepContext:
        return StepContext(
            job_dir=run.job_dir, parameters=run.params, results=dict(run.results["results"]),
            tools=self.tools, state=self.workflow_state, scratch=scratch,
            call_tool=self.call_tool, container_path=self.normalize_path,
            copy_local_input=self._copy_local_input, copy_allocated=self._copy_allocated,
            say=self._step_print, log_details=self.verbosity != VERBOSITY_LOW,
            ligand_folder_roots=self.ligand_folder_roots, max_ligand_files=self.max_ligand_files,
        )

    def _stop_requested(self, run: _Run) -> bool:
        """Whether the run is cancelled, noting a Stop requested since the last Step."""
        if not run.cancelled and run.cancel_event is not None and run.cancel_event.is_set():
            run.cancelled = True
            logger.info("Workflow %s: cancellation requested, stopping before next step", self.current_job_id)
        return run.cancelled

    def _reload(self, run: _Run) -> None:
        """Before each Step: the Job's latest Parameters and state, which may have changed since
        the run began (a Revision saved by another front end)."""
        if not run.state_manager:
            return
        latest_params = run.state_manager.load_latest_parameters()
        if isinstance(latest_params, dict):
            run.params = latest_params
        if run.recorder is not None and run.run_number is not None:
            run.recorder.note_run_parameters(run.run_number)
        latest_state = run.state_manager.load_latest_state()
        if isinstance(latest_state, dict):
            self.workflow_state = copy.deepcopy(latest_state)

    def _report(self, step: str, result: Any, summary: str, job_dir: Path) -> None:
        """A Step's closing line from its outcome: \u2705 only when the result is ok and names
        nothing; otherwise \u26a0\ufe0f with the status and one line per named problem, each also
        written to the job log."""
        outcome = interpret_step(step, result)
        if outcome.ok:
            self._step_print(f"   \u2705 {summary}")
            return
        qualifier = outcome.status if outcome.status != "ok" else "with warnings"
        self._step_print(f"   \u26a0\ufe0f {summary} ({qualifier}):")
        for note in outcome.notes:
            self._step_print(f"      - {note}")
            _job_log(job_dir, "WARNING", f"{step}: {note}")

    @staticmethod
    def _log_step_done(run: _Run, step: str, started: float, detail: str) -> None:
        _job_log(run.job_dir, "INFO", f"{step} completed in {time.time() - started:.1f}s: {detail}")

    def _announce_end(self, run: _Run) -> None:
        """The run's status and closing line, once every listed Step ran or the run was cancelled."""
        results = run.results
        if run.cancelled:
            results["status"] = RunStatus.CANCELLED
            results["errors"].append("Workflow cancelled by user request")
            self._step_print("\n\u23f9 WORKFLOW CANCELLED (stopped before the next step)\n")
            end_line = "\u23f9 WORKFLOW CANCELLED"
        else:
            # A Step that delivered less than asked keeps the run "completed" but changes how it
            # is announced.
            results["status"] = RunStatus.COMPLETED
            if run_outcome(results).verdict is RunVerdict.COMPLETED_WITH_WARNINGS:
                end_line = "\u26a0\ufe0f WORKFLOW COMPLETED WITH WARNINGS"
            else:
                end_line = "\u2705 WORKFLOW COMPLETED SUCCESSFULLY"
            self._step_print(f"\n{end_line}\n")
        if self.verbosity == VERBOSITY_NORMAL:
            logger.info("\n" + "=" * 80 + f"\n{end_line}\n" + "=" * 80)
