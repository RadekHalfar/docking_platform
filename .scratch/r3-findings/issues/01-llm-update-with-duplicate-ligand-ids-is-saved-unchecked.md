# An LLM-extracted update with duplicate ligand IDs is saved unchecked

Status: fixed in Stage 12 (0e37a46), awaiting the owner's acceptance
Found in: R3's real Session run, 2026-12-06 (`docs/reviews/R3-2026-12-06.md`, R3-49), CLI in a
throwaway `:r3` stack with local Ollama `gemma3:4b`.
Severity: medium. No wrong result was saved: the dock refused the run, and the guards held.

## Evidence
- `set ligands to ATP` on a Job that docked ATP and HEM was extracted as
  `ligand_ids: ['ATP', 'ATP']` and saved as a new Revision (`_handle_update_parameters` →
  `_persist_parameter_updates`, `nlp_orchestrator.py`).
- The Rerun downloaded and prepared two ligands, then the dock failed:
  `duplicate ligand stem 'ATP': …/prepared/ATP.pdbqt, …/prepared/ATP.pdbqt`.
- Pending changes were kept, `save results` was refused (`parameters changed since last docking`),
  and the state-only `undo 2` was refused. The same command phrased `change ligand to ATP` gave
  `['ATP']` and the sequence completed.

## Recommendation
Validate LLM-extracted updates at the boundary: de-duplicate `ligand_ids` (or refuse them with a
message naming the duplicate) before a Revision is written, in the CLI and the GUI chat alike.
Fits Stage 12's scope (shape normalisation at the LLM boundary).
