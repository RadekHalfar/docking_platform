# A whole Workflow against natively started services sends `/app/...` paths

Status: open (low; documented as unsupported)
Found in: Stage 19b, 2026-12-17, docs audit (finding 12).

The orchestrator maps a Job's host paths to the containers' `/app/...` paths
(`common/path_utils.to_container_path`, called from `services/llm_orchestrator/orchestrator.py`).
A service started natively (`python3 -m services.<name>.server`) receives those `/app/...` paths,
and with no `MCP_PATH_ROOTS` its path roots are the containers' folders too
(`common/config.py` `DEFAULT_PATH_ROOTS`). The service then reads and writes under `/app` on the
host, which normally does not exist or is not writable.

Observed: by reading the code. Unverified: no native Workflow was run end to end.

Docs now say a whole Workflow against native services is not supported, and that a native service
needs `MCP_PATH_ROOTS` for the folders it is given (`docs/INSTALLATION.md` "Starting Services",
README).

Recommendation: leave unless a native Workflow is wanted; then make the container root a setting
of the orchestrator (no mapping when the services run natively) and document it.

## Comments
