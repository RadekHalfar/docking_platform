# A second receptor-fallback cause: pdb2pqr exits 1 with a bare RuntimeError

Status: open (needs triage)
Found in: `/plan-stage 5` prototype, 2026-12-03.
Severity: low. The result is honest (`charges: none`, `partial` batch), but the reported reason
carries no detail a caller or a maintainer could act on.

## Evidence
Measured against `mcp-protein-preparer:stage4` in a throwaway stack on 2026-12-03, on `3ERT.pdb`
(oestrogen receptor + 4-hydroxytamoxifen, no insertion codes):

    "conversion_method": "manual_rigid",
    "charges": "none",
    "fallback_reason": "pdb2pqr exited 1: RuntimeError"

The exception class is all that reaches the result; pdb2pqr's own message is not in it. Whether
3ERT itself is preparable is unknown — the reason does not say what pdb2pqr objected to.

## Options
Carry pdb2pqr's stderr tail (bounded, newline-collapsed) into `fallback_reason`, then re-measure
3ERT to see whether a real limitation hides behind it. Touches M1 protein-preparer code.
