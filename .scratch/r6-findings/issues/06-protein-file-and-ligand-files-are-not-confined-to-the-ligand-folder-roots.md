# protein_file and ligand_files are not confined to the Ligand-folder roots

Status: closed 2026-12-22 by `f31799a` (owner: `/amend-acceptance 6b yes`, re-frozen; Step 1 applies the roots to `protein_file` and `ligand_files`)
Severity: low (in the GUI container the reachable files are mostly other Jobs' files)
Found in: review R6, 2026-12-17 (security pass, N3).

## Evidence
- `protein_file` and `ligand_files` are checked for extension and existence only
  (`workflow_parser.py` `validate_local_file`; `orchestrator.py` local-input copy), while
  `ligand_folder` must lie inside the output base, `DOCKING_LIGAND_FOLDER_ROOTS` (and, for the CLI,
  its working directory).
- The LLM may propose these paths and a GUI client may type them in chat: any readable
  `.pdb/.cif/.sdf/.mol/.mol2/.pdbqt` file of the orchestrator's process is copied into the Job
  folder, where `/files/<job>/...` serves it.

## Recommendation
Apply the same roots to `protein_file` and `ligand_files`, and document it under "Untrusted
input". Check the frozen checks that dock files from `tests/fixtures` (Stage 6b and others) first:
the CLI's working-directory root covers them on the host, but not every harness runs from there.

## Comments
- 2026-12-22, R9 (R9-1, `f5e2d05`): Step 1 now refuses, before any copy, a local input whose extension is not a protein or ligand structure extension, on every route (the Redock path skipped the parser's check, so a settings file or `/proc/1/environ` reached the Job folder the GUI serves). Confining the files to allowed roots stays open here, for the owner.
- 2026-12-22, R9: closed by `f31799a`. Two docker-tier checks dock files from `/workspace/tests/fixtures`, outside the roots, and need `/amend-acceptance 13 17`: `tests/acceptance/13/test_stage13_docker.py:129-130`, `tests/acceptance/17/test_stage17_docker.py:152`.
