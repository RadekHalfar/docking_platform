# A dock whose box misses the receptor reports success with affinity 0.000

Status: fixed in Stage 24 (2026-12-25): a box that holds no receptor ATOM is refused before anything is written (EC2)
Found in: R3's real Session run, 2026-12-06 (`docs/reviews/R3-2026-12-06.md`, R3-52).
Severity: unknown. The cause is most likely the reviewer's arbitrary box, not a regression.

## Evidence
- 6LU7 with ATP, box centre (10 or 12, 20, 30), size 25 Å, Moldina (PSO): every pose of both runs
  (CLI and GUI) scored `0.000`; `ATP_out.pdbqt` reads `REMARK VINA RESULT: 0.000`,
  `INTER + INTRA: 0.000`, `INTER: 1.000`. The GUI viewer shows the ligand outside the protein.
- Both front ends reported "Docking completed: 1 successful" and the Step outcome `ok`.
- Stage 5's redocking gate (three complexes within 2.0 Å) shows real boxes dock and score.

## Recommendation
Decide whether a box with no receptor atoms inside it should be refused before docking (or the
result marked, e.g. a Step note), since a 0.000 "success" can be read as a real score. Check the
box against the prepared receptor's coordinates first, to confirm the cause.
