# A second receptor-fallback cause: pdb2pqr exits 1 with a bare RuntimeError

Status: closed — a real limitation, named in full since Stage 28 (`aa8e105`)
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

## Answer (Stage 28, `aa8e105`)

A real limitation hides behind 3ERT's exit 1, and the receptor path now says what it is. pdb2pqr
ends its stderr with the bare exception class it raises `from err`, so `_last_meaningful_line`
answered `RuntimeError`; it now takes the last marked line that carries a message of its own.
Measured 2026-12-28: `pdb2pqr exited 1: ValueError: Too few atoms present to reconstruct or cap
residue PRO A 552 in structure! This error is generally caused by missing backbone atoms in this
biomolecule; you must use an external program to complete gaps in the biomolecule backbone. Heavy
atoms missing from PRO A 552:  C O CB CG CD OXT CA`. The deposited structure's last proline has no
backbone, which pdb2pqr is right to refuse; nothing of ours is broken, and the fallback is
labelled as it should be.
