# download_structures with `formats` given as a list raises AttributeError

Status: closed (fixed in review R11)
Severity: low
Found in: `/plan-stage 15 16 17`, Stage 16's acceptance-author, 2026-12-16.

## Evidence
`download_structures` with `formats` as a list (not an object) fails with
`'list' object has no attribute 'get'`, answered as -32000. The envelope checks argument names, not
types (`common/mcp_base.py` `validate_arguments`). After Stage 16's EC7 the caller will see the
generic internal-error message instead of that text.

## Recommendation
Check `formats`' type in the handler and refuse it with a `ValueError` (-32000 with a message), or
add type checks to the envelope's -32602 rule.

## Comments
- 2026-12-16, Stage 16: the reply changed with the new error rule. The `AttributeError` is an
  unexpected failure, so the caller now gets `Tool execution failed: internal error (ref <8 hex>)`
  and the traceback is in the service log under that ref. The defect itself is unchanged.

## Resolution
Review R11 reproduced it against a throwaway stack (`formats: ["pdb"]` answered
`-32000 Tool execution failed: internal error (ref ...)`) and `download_structures` now checks
both argument shapes itself, naming the argument: `formats must be an object ...` and
`ligand_ids must be a list of component ids, not a string` (the same bug one argument over,
found as R11-2 -- a `ligand_ids` string was read one character at a time). Both are a Tool
refusal (-32000 with the reason), not -32602: the envelope's -32602 list is fixed by
`contracts/mcp-envelope`, and widening it to declared argument types is R11-1, an owner
decision.
