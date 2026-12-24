"""
LLM Orchestrator

This module provides natural language workflow orchestration for the docking system.
Uses pluggable LLM providers to parse user input and coordinate MCP services.

The names below are resolved on first use (PEP 562), so importing the package imports none of
its modules: a caller that needs the orchestrator does not load the LLM adapters, and the
reverse.
"""

import importlib
from typing import Any

#: Each public name and the submodule that defines it.
_SOURCES = {
    'WorkflowOrchestrator': 'orchestrator',
    'BaseLLMClient': 'llm_base',
    'LLMError': 'llm_base',
    'LLMTransportError': 'llm_base',
    'LLMAuthError': 'llm_base',
    'LLMRequestError': 'llm_base',
    'LLMResponseError': 'llm_base',
    'LLMEmptyResponseError': 'llm_base',
    'OllamaAdapter': 'llm_adapters',
    'OpenAIAdapter': 'llm_adapters',
    'AnthropicAdapter': 'llm_adapters',
    'OpenAICompatibleAdapter': 'llm_adapters',
    'MetaCentrumAdapter': 'llm_adapters',
    'NO_LLM_PROVIDER': 'llm_factory',
    'create_llm_client': 'llm_factory',
    'is_llm_configured': 'llm_factory',
    'LLMReplyError': 'workflow_llm_parser',
    'parse_workflow_with_llm': 'workflow_llm_parser',
    'parse_followup_with_llm': 'workflow_llm_parser',
    'generate_llm_follow_up_question': 'workflow_llm_parser',
    'extract_updates_with_llm': 'workflow_llm_parser',
    'extract_updates_from_command_with_llm': 'workflow_llm_parser',
    'ParameterChange': 'workflow_llm_parser',
    'read_change': 'workflow_llm_parser',
    'Intent': 'intent',
    'recognize_intent': 'intent',
    'split_commands': 'intent',
    'asks_for_a_chain': 'intent',
    'deterministic_intent': 'intent',
    'classify_session_intent': 'intent',
    'split_command_sequence': 'intent',
    'llm_split_command_sequence': 'intent',
    'WorkflowParser': 'workflow_parser',
    'WorkflowStateManager': 'workflow_state_manager',
    'InteractiveSession': 'interactive_session',
    'SAVE_BLOCK_CODES': 'interactive_session',
    'SaveBlock': 'interactive_session',
    'save_block': 'interactive_session',
    'save_results_bundle': 'interactive_session',
    'timestamped_bundle_name': 'interactive_session',
    'validate_bundle_name': 'interactive_session',
    'compute_rerun_steps': 'rerun_planner',
    'describe_rerun_plan': 'rerun_planner',
    'missing_required_params': 'rerun_planner',
    'load_job_affinities': 'job_comparator',
    'compare_jobs': 'job_comparator',
    'find_prunable_jobs': 'job_cleanup',
    'delete_jobs': 'job_cleanup',
    'discard_unstarted_job': 'job_cleanup',
}

__all__ = list(_SOURCES)


def __getattr__(name: str) -> Any:
    try:
        module = _SOURCES[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
    value = getattr(importlib.import_module(f"{__name__}.{module}"), name)
    globals()[name] = value
    return value


def __dir__() -> list:
    return sorted(set(globals()) | set(_SOURCES))
