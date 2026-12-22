# A truncated LLM reply can be read as its inner object

Status: closed (R9-21, `4f45a9b`: an object inside one that never closes is not taken for the reply)
Severity: low

## Evidence
`_extract_json_object('{"services": ["dock"], "parameters": {"ph": 6}', …)`, whose outer object is
never closed, returns `{"ph": 6}` (`services/llm_orchestrator/workflow_llm_parser.py`). A request is
then refused for its missing `services`; a follow-up or Session update finds none of its keys
and extracts nothing, where no JSON would have been reported.

## Recommendation
Without one of the wanted keys, return None instead of the first object, or refuse an object inside
an unclosed one. Stage 12's design leaves the case open.
