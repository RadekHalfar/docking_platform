# The CLI's ligand chooser takes component ids of one to four characters only

Status: closed by Stage 23 (`fe34396`: the CLI calls `is_probable_component_id`, 1–5 characters)
Severity: low (a typed five-character id is read as a name; nothing breaks)
Found in: Stage 17, 2026-12-17, during the docs sweep for EC5.

## Evidence
- `rcsb-downloader` accepts component ids of 1–5 ASCII letters or digits since Stage 17
  (`services/rcsb_downloader/__init__.py`, `_is_probable_chem_comp_id`).
- The CLI's own copy of that check, used when the user answers the "which ligand?" question,
  still reads `[A-Za-z0-9]{1,4}` (`nlp_orchestrator.py`, `_is_probable_chem_comp_id`), and
  `docs/LLM_ORCHESTRATION.md` ("component ID of 1–4 letters or digits") says the same.
- So typing `A1I98` at that prompt is refused as "not a component ID" instead of being taken.

## Recommendation
Make the CLI use the service's rule (one shared helper in `common/`, so the two cannot drift), and
update the page. EC5 named only the service, so this stage left the CLI as it was. Check the
frozen CLI checks (Stages 9, 10, 12) for a five-letter answer that is meant to read as a name
before changing it.

## Comments
- 2026-12-17 (review R6, docs audit D6): `docs/LLM_ORCHESTRATION.md` told the user to type a
  five-character id at the prompt; it now says to choose it by its number. Left open: widening the
  CLI rule to 1-5 also makes auto-resolution read a five-letter name as an id, which the frozen CLI
  checks (Stages 8, 9, 10, 12, 13) should be read against first. The spec axis of R6 lists it too.
