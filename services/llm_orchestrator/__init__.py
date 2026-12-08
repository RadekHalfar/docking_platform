"""
LLM Orchestrator

This module provides natural language workflow orchestration for the docking system.
Uses pluggable LLM providers to parse user input and coordinate MCP services.
"""

from .orchestrator import WorkflowOrchestrator
from .llm_base import (
    BaseLLMClient,
    LLMError,
    LLMTransportError,
    LLMAuthError,
    LLMRequestError,
    LLMResponseError,
    LLMEmptyResponseError,
)
from .llm_adapters import (
    OllamaAdapter,
    OpenAIAdapter,
    AnthropicAdapter,
    OpenAICompatibleAdapter,
    MetaCentrumAdapter,
)
from .llm_factory import NO_LLM_PROVIDER, create_llm_client, is_llm_configured
from .workflow_llm_parser import (
    LLMReplyError,
    parse_workflow_with_llm,
    parse_followup_with_llm,
    generate_llm_follow_up_question,
    extract_updates_with_llm,
    classify_session_intent,
    extract_updates_from_command_with_llm,
    split_command_sequence,
    _llm_split_command_sequence,
)
from .workflow_parser import WorkflowParser
from .workflow_state_manager import WorkflowStateManager
from .interactive_session import (
    InteractiveSession,
    SAVE_BLOCK_CODES,
    SaveBlock,
    save_block,
    save_results_bundle,
    timestamped_bundle_name,
    validate_bundle_name,
)
from .rerun_planner import compute_rerun_steps, describe_rerun_plan, missing_required_params
from .job_comparator import load_job_affinities, compare_jobs
from .job_cleanup import find_prunable_jobs, delete_jobs, discard_unstarted_job

__all__ = [
    'WorkflowOrchestrator',
    'WorkflowParser',
    'WorkflowStateManager',
    'InteractiveSession',
    'SAVE_BLOCK_CODES',
    'SaveBlock',
    'save_block',
    'save_results_bundle',
    'timestamped_bundle_name',
    'validate_bundle_name',
    'compute_rerun_steps',
    'describe_rerun_plan',
    'missing_required_params',
    'BaseLLMClient',
    'LLMError',
    'LLMTransportError',
    'LLMAuthError',
    'LLMRequestError',
    'LLMResponseError',
    'LLMEmptyResponseError',
    'LLMReplyError',
    'OllamaAdapter',
    'OpenAIAdapter',
    'AnthropicAdapter',
    'OpenAICompatibleAdapter',
    'MetaCentrumAdapter',
    'create_llm_client',
    'is_llm_configured',
    'NO_LLM_PROVIDER',
    'parse_workflow_with_llm',
    'parse_followup_with_llm',
    'generate_llm_follow_up_question',
    'extract_updates_with_llm',
    'classify_session_intent',
    'extract_updates_from_command_with_llm',
    'split_command_sequence',
    '_llm_split_command_sequence',
    'load_job_affinities',
    'compare_jobs',
    'find_prunable_jobs',
    'delete_jobs',
    'discard_unstarted_job',
]
