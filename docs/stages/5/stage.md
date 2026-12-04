# Stage 5 — A4: redocking validation harness

Status: IN PROGRESS

Kind: **defect** · Module: M4 (the harness, tests and docs; the code under test is M1) · Closes:
the Q1 quality attribute's measured check (CF-2); no R0 finding alone · Opens:
`.scratch/stage5-findings/issues/` (two receptor-fallback findings measured during this design)

## Goal
Make "the docking scores are trustworthy" a number anyone can re-measure: re-dock the native
ligand of three known complexes through the real stack and require the best-affinity pose within
2.0 Å in-place RMSD of the crystal pose, with the affinities recorded as a baseline for later
stages.

## Scope
- In: a `validation` test tier (opt-in, `-m validation`) that runs a full tool-service workflow
  against a throwaway compose project; the three complexes 1HSG, 6W63 and 1STP with their crystal
  ligands; in-place symmetry-corrected RMSD (RDKit `rdMolAlign.CalcRMS`) between the best-affinity
  pose and the crystal pose; a committed baseline file of affinities, RMSDs and tolerances with the
  `preparation_version` and image tag that produced them; a `docs/benchmarks/` note on how to
  re-run it; a `chem-runner` dev-profile compose service so the tier runs inside an image that has
  RDKit.
- Out: changing any preparation or docking code (Stages 2–4 did that), the two receptor-fallback
  findings this design measured included; CI (too slow, needs the binary and RCSB); the
  orchestrator and both front ends (the tier calls the tool services directly); tuning search
  parameters to hit the threshold — a miss is a finding, not a dial.

## Exit criteria
- `python3 -m pytest -m validation` on Stage 1's throwaway-stack harness re-docks all three
  complexes and reports, per complex, every repeat's best-pose RMSD, the mode affinities and the
  elapsed seconds, for both search algorithms.
- **The hard gate**: for each complex, at least one of three repeats of the default PSO search
  (`docking_algorithm: "moldina"`, `population: 500`) puts the best-affinity pose within 2.0 Å
  in-place RMSD of the crystal pose. Three repeats are needed because the search is stochastic and
  seedless: one repeat in five missed on 1HSG (5.95 Å) and on 1STP (7.83 Å) in the design's
  measurements, while every complex's best of five was ≤ 1.27 Å. The median of the three repeats is
  recorded beside the gate as the drift signal (owner, 2026-12-04).
- **The Vina cross-check**: one Vina-mode run per complex, recorded, gated per complex as the
  baseline says — 1HSG and 1STP at 2.0 Å (measured 5/5 within 0.78 Å), 6W63 recorded without a
  mode-1 gate, because Vina's top-ranked X77 pose sat 6.19–6.23 Å from the crystal pose in 8 of 10
  runs at both exhaustiveness 8 and 32, at an unchanged affinity, while its best of nine modes came
  back to 1.1–1.7 Å. That behaviour is documented in `docs/benchmarks/redocking.md` as a measured
  property of Vina's ranking on this ligand, not as a defect (owner, 2026-12-04).
- Every run is evidence about the trustworthy preparation path, asserted per complex: the receptor
  reports `conversion_method: "meeko_polymer"`, `charges: "amber"`, `ph_method: "propka"`; the
  ligand reports `conversion_method: "meeko"` with `ph_applied: true`; the pose conversion reports
  `conversion_method: "meeko"`; both `preparation_version` values equal the repository's
  `PREPARATION_VERSION` constants; and the receptor's `dropped_residues` names the native ligand,
  so the pose was docked into an apo receptor.
- The baseline file is committed with the design's five repeats per complex per setting, the
  per-complex gates, and the affinity tolerances the owner set on 2026-12-04: ±1.0 kcal/mol on the
  median of the PSO repeats (the measured spread among runs that found the pose was ≤ 0.8) and
  ±0.5 on the single Vina number (measured spread ≤ 0.31). RMSD is the hard gate; an affinity
  outside tolerance fails with its measured number, to be explained or re-baselined deliberately,
  never waved through.
- One full run finishes inside 10 minutes wall clock on the owner's host (measured: ~6 minutes with
  the owner's stack and other projects running), and the budget is recorded in
  `docs/benchmarks/redocking.md` (Q7). The budget is per run: the acceptance tier spends two of
  them, because one run is deliberately judged against an impossible gate to prove that a miss
  fails with its numbers, so `pytest -m validation` over `tests/acceptance/5` takes about
  12 minutes.
- The owner's running stack is untouched: the tier asserts the `dockingtest-` project name it
  created, and that the `mcp-*` containers' ids and start times, and the mtimes under the
  repository's `orchestrator_output/` and `cache/`, are unchanged across the run.
- A complex that misses its gate fails the test with its measured numbers (all three repeats) and
  the stage stops for the owner with the named options — swap the complex, raise exhaustiveness or
  the population within the cost budget, or accept two of three with the third documented. The
  threshold is never relaxed to make the stage close (G2, owner's decision 2026-12-01).

## Real-data example
This stage *is* the real-data example for the chemistry group: three real complexes docked
end to end, each pose measured against its crystal structure.

## Design
### Approach
A redocking run is the existing workflow with one extra step in front of it: the ligand that gets
prepared and docked is the complex's own crystal ligand, lifted out of the complex's PDB file, and
the pose that comes back is measured against that same ligand's crystal coordinates.

Per complex, the tier does:

1. `download_structures(protein_id, ligand_ids=[comp])` → the complex PDB plus the RCSB *ideal*
   SDF of the component. The ideal SDF is the bond-order template only; its coordinates are never
   docked.
2. Lift the component's `HETATM` lines (comp id, chain, residue number, hydrogens dropped by the
   element column) into a PDB block, read it with RDKit, and give it bond orders with
   `AssignBondOrdersFromTemplate(ideal, instance)`. Write the result as the crystal SDF. This is
   needed because RCSB serves ideal coordinates per component, not the deposited instance, and
   because a PDB block carries no bond orders.
3. Box: centre = the crystal ligand's centroid; size per axis = `max(20.0, extent + 10.0)`,
   rounded to 0.1 Å, recorded in the baseline so the box is never re-derived differently.
4. `prepare_ligands([crystal.sdf], generate_3d=false, optimize=false)` → the crystal geometry is
   kept (Stage 3's `ph` decision), protonated at pH 7.4 and typed by Meeko.
5. `prepare_proteins([complex.pdb])` → pdb2pqr/PROPKA then Meeko `Polymer`. The native ligand is a
   non-standard residue, so it is dropped and the receptor is apo without any extra step; the tier
   asserts the drop rather than assuming it.
6. `run_docking(..., num_modes=9, cpu=4)`: three times in the default PSO mode (`population: 500`),
   once in `vina` mode (`exhaustiveness: 8`).
7. `convert_docked_poses(..., formats=["sdf"])` → one multi-pose SDF; mode 1 is the best affinity.
8. RMSD: `rdMolAlign.CalcRMS` between charge- and hydrogen-blind skeletons of the pose and the
   crystal ligand — in place, no superposition, symmetry-corrected. Symmetry equivalences are
   handled and a protonation difference between the docked ligand and the crystal record cannot
   break the atom match. `GetBestRMS` is *not* usable here: it superimposes the probe first, so a
   pose with the right conformation in the wrong place scores 0.0 (measured in
   `mcp-ligand-preparer:stage4`, RDKit 2026.09.1: a benzene fixture translated 1.5 Å gives
   `GetBestRMS` 0.0000 and `CalcRMS` 1.5000).
9. Compare against the committed baseline: RMSD gate, affinity tolerance, elapsed budget.

The whole per-complex sequence runs *inside* a one-off container of the ligand-preparer image in
the throwaway project, because RDKit, Meeko and the services' hostnames are all available only
there. A host-side launcher test (`-m validation`) brings the stack up, runs that container, and
asserts the owner's stack was untouched — the same two-level shape `tests/test_docker_integration.py`
already uses for the `docker` tier.

These numbers were measured during this design against `*:stage4` images in a throwaway stack on
2026-12-03/04 — five repeats per setting, in-place RMSD of the best-affinity pose, box as above,
defaults otherwise. The owner's own stack and other compose projects were running, so the seconds
are an upper bound:

| Complex | Ligand | Heavy atoms | Rot. bonds | PSO (pop. 500) mode-1 RMSD (Å) | PSO affinity | Vina (exh. 8) mode-1 RMSD (Å) | Vina affinity | PSO s | Vina s |
|---|---|---|---|---|---|---|---|---|---|
| 1HSG | MK1 | 45 | 14 | 1.274 / **5.949** / 0.494 / 0.477 / 0.632 | −10.3 / −8.7 / −10.2 / −11.0 / −10.3 | 0.380 / 0.380 / 0.259 / 0.375 / 0.282 | −11.52 / −11.53 / −11.48 / −11.52 / −11.50 | 11–16 | 115–172 |
| 6W63 | X77 | 34 | 8 | 1.646 / 1.240 / 1.176 / 1.335 / 1.231 | −7.2 / −7.4 / −7.7 / −7.4 / −7.7 | **6.228 / 1.159 / 6.207 / 6.214 / 6.187** | −7.90 / −7.97 / −7.97 / −7.91 / −7.95 | 2–3 | 16–17 |
| 1STP | BTN | 16 | 5 | 0.483 / 1.996 / 1.385 / 0.808 / **7.830** | −6.9 / −5.5 / −5.7 / −6.3 / −5.1 | 0.577 / 0.666 / 0.778 / 0.691 / 0.658 | −7.37 / −7.39 / −7.45 / −7.14 / −7.16 | 1–2 | 6–8 |

What the repeats show, and what the gate is built on:
- The PSO search is stochastic and seedless (`--seed` is not exposed — Future Work), and it fails
  outright about one run in five on 1HSG and 1STP: the miss is not a near-miss but a different
  placement (5.9 Å, 7.8 Å), and its affinity gives it away (−8.7 and −5.1 against medians of −10.3
  and −5.7). Raising `population` to 8000 shrank the outlier (2.17 Å, 2.07 Å) without changing its
  rate, at twice the time, so the stage gates the product default and takes three repeats instead.
  6W63 passed 5/5 in the table, but an earlier three-repeat set on the same images and box gave
  1.425 / **2.871** / 1.264 Å, so its miss rate is of the same order; counting all eight repeats,
  each complex missed once.
- Vina mode is near-deterministic on 1HSG and 1STP, and 3–20× slower. On 6W63 it ranks a pose
  6.2 Å away first, at the same affinity as the crystal-like pose it also finds (best of nine modes
  1.1–1.7 Å); exhaustiveness 32 did not change that. Hence the per-complex Vina gate.

### Public interface (used by the acceptance checks)
Commands:

    python3 -m pytest -m validation                      # host: stack up, run, isolation checks
    DOCKING_IMAGE_TAG=<tag> python3 -m pytest -m validation

Environment read by the tier:

| Variable | Meaning | Default |
|---|---|---|
| `DOCKING_IMAGE_TAG` | images the throwaway stack uses | `latest` |
| `DOCKING_HARNESS_INSIDE` | `1` inside the one-off container; the per-complex tests skip without it | unset |
| `DOCKING_VALIDATION_REPEATS` | PSO repeats per complex, overriding the baseline's `tier_repeats` when set (the Vina cross-check always runs once) | the baseline's `tier_repeats.moldina`, i.e. 3 |
| `DOCKING_VALIDATION_REPORT` | **host** path the launcher writes the measured-numbers JSON to; nothing is written when unset | unset |
| `DOCKING_VALIDATION_BASELINE` | baseline file the run is judged against, so a deliberately impossible gate can be exercised | the committed baseline |

The measuring happens inside the one-off container, whose repository mount is read-only, so the
inner run writes its report into the shared cache volume at
`/app/cache/validation/<project>/report.json` and the host launcher copies it out to
`DOCKING_VALIDATION_REPORT`. The report's shape:

```json
{
  "project": "dockingtest-ab12cd34", "image_tag": "stage4", "elapsed_seconds": 231.4,
  "complexes": [{
    "pdb_id": "6W63",
    "receptor": {"conversion_method": "meeko_polymer", "charges": "amber",
                 "ph_method": "propka", "preparation_version": 2,
                 "dropped_residues": ["X77"]},
    "ligand": {"conversion_method": "meeko", "ph_applied": true,
               "rotatable_bonds": 8, "preparation_version": 2},
    "poses": {"conversion_method": "meeko"},
    "runs": {"moldina": {"rmsd": [1.264, 1.425, 1.231],
                         "rmsd_best_mode": [1.264, 1.051, 1.231],
                         "affinities": [[-7.6, -7.4], [-7.6, -7.3], [-7.7, -7.4]],
                         "seconds": [2.4, 2.3, 2.6]},
             "vina": {"rmsd": [6.207], "rmsd_best_mode": [1.195],
                      "affinities": [[-7.95, -7.6]], "seconds": [16.7]}}
  }]
}
```

Per algorithm, `rmsd` lists one in-place best-affinity-pose RMSD per repeat (three for PSO, one for
Vina), `rmsd_best_mode` the lowest RMSD among that repeat's nine modes (the number that shows
whether a miss is the search or the ranking — on 6W63 it is Vina's only honest signal, since its
mode-1 number is not gated), `affinities` the modes of each repeat with the best first, and
`seconds` each repeat's elapsed time.

**The report is written whether the run passes or fails.** A missed gate's measured numbers exist
nowhere else, and the stage stops for the owner with them.

`tools/redocking.py` (M4), the functions the acceptance checks call directly:

```python
def crystal_ligand_block(pdb_text: str, comp_id: str, chain: str, res_num: str) -> str
    """The component's HETATM lines as a PDB block, hydrogens and deuterium dropped by the
    element column, terminated by END. Raises LookupError when no atom matches."""

def docking_box(extent: Sequence[float], padding: float = 10.0, minimum: float = 20.0) -> list[float]
    """Per-axis box size: max(minimum, extent + padding), rounded to 0.1."""

def centre_and_extent(mol) -> tuple[list[float], list[float]]
    """The conformer's centroid and per-axis extent, rounded to 0.001 / 0.01."""

def crystal_ligand(pdb_text: str, template_sdf: str, comp_id: str, chain: str, res_num: str)
    """The deposited instance as an RDKit molecule with the template's bond orders.
    Raises RedockingSetupError when the template and the instance do not match."""

def heavy_skeleton(mol)
    """A charge- and hydrogen-blind copy, for an atom match that survives protonation."""

def best_pose_rmsd(pose, crystal) -> float
    """In-place, symmetry-corrected RMSD (rdMolAlign.CalcRMS), rounded to 0.001. Takes the two
    molecules as handed over and applies heavy_skeleton to each itself. Never superimposes:
    a redocking RMSD measures where the pose sits, so an aligned RMSD (GetBestRMS) would pass
    a pose docked outside the pocket."""

def affinity_finding(measured: float, baseline: float, tolerance: float) -> str | None
    """None when |measured - baseline| <= tolerance, else the finding line to fail with."""

def rmsd_finding(measured: float, gate: float) -> str | None
    """None when measured <= gate, else the finding line to fail with, carrying both numbers."""

def load_baseline(path: str | os.PathLike) -> dict
    """The committed baseline, with its complexes, boxes, tolerances and budget."""
```

File format — `docs/benchmarks/redocking_baseline.json` (the committed contract the tier reads).
Every complex entry carries `pdb_id`, `comp_id`, `chain`, `res_num`, `heavy_atoms`,
`rotatable_bonds`, `centre` and `box_size`, because `crystal_ligand` and the box are derived from
them, and one `runs` block per algorithm carrying that algorithm's settings, its gate, the design's
five repeats and the affinity baseline with its tolerance. A `rmsd_gate` of `null` means recorded,
not gated, and carries a `note` saying why. Only 1HSG's entry is shown:

```json
{
  "measured": "2026-12-04",
  "image_tag": "stage4",
  "preparation_version": {"ligand": 2, "receptor": 2},
  "host": {"cpu_limit": 10, "memory_limit": "8G",
           "note": "moldina-runner compose limits; owner's stack running alongside"},
  "budget_seconds": 600,
  "tier_repeats": {"moldina": 3, "vina": 1},
  "complexes": [
    {
      "pdb_id": "1HSG", "comp_id": "MK1", "chain": "B", "res_num": "902",
      "heavy_atoms": 45, "rotatable_bonds": 14,
      "centre": [13.073, 22.467, 5.557], "box_size": [24.9, 20.2, 20.0],
      "runs": {
        "moldina": {
          "settings": {"population": 500, "num_modes": 9, "cpu": 4},
          "statistic": "best_of_repeats", "rmsd_gate": 2.0,
          "rmsd": [1.274, 5.949, 0.494, 0.477, 0.632],
          "rmsd_median": 0.632,
          "affinity": [-10.3, -8.7, -10.2, -11.0, -10.3],
          "affinity_baseline": -10.3, "affinity_tolerance": 1.0,
          "seconds": [16.3, 14.7, 11.8, 16.0, 10.9]
        },
        "vina": {
          "settings": {"exhaustiveness": 8, "num_modes": 9, "cpu": 4},
          "statistic": "single", "rmsd_gate": 2.0,
          "rmsd": [0.380, 0.380, 0.259, 0.375, 0.282],
          "affinity": [-11.52, -11.53, -11.48, -11.52, -11.50],
          "affinity_baseline": -11.52, "affinity_tolerance": 0.5,
          "seconds": [132.7, 115.2, 172.4, 139.5, 121.7]
        }
      }
    }
  ]
}
```

6W63's `runs.vina` carries `"rmsd_gate": null` with
`"note": "top-ranked pose 6.19-6.23 A from the crystal pose in 8 of 10 design runs at
exhaustiveness 8 and 32, affinity unchanged; best of nine modes 1.1-1.7 A"`.

`rmsd_median` and `affinity_baseline` are the medians of the five design repeats recorded in the
same block, so both are re-derivable from the file itself.

The tier compares, per complex: the best of its three PSO repeats against `runs.moldina.rmsd_gate`
(the hard gate), the median of those repeats and the single Vina run against the baseline's
numbers, and the affinity against `affinity_baseline ± affinity_tolerance` — for PSO the median of
the three repeats' best affinities, for Vina its single best affinity. That is the one affinity
rule; there is no second one.

`pytest -m validation` selects both this stage's acceptance launcher and `tests/validation/`, which
would dock everything twice; `docs/benchmarks/redocking.md` names the single-run invocations
(`python3 -m pytest tests/validation -m validation`).

Compose service added (`docker-compose.yml`, `docker/compose.harness.yml`):

    chem-runner    # profiles: ["dev"]; image mcp-ligand-preparer:${DOCKING_IMAGE_TAG:-latest}
                   # repo at /workspace:ro, PYTHONPATH=/workspace, working_dir /workspace,
                   # the stack's shared cache/output volumes, mcp-network

### Slices, ports and adapters touched (A4 category for each dependency)
No port is added or changed. The tier is a new consumer of existing interfaces:

| Dependency | A4 category | How this stage uses it |
|---|---|---|
| The four tool services over JSON-RPC | remote but owned | the real adapters, live in the throwaway stack; `common/mcp_client.call_mcp_tool` as today. The port and fake land in Stage 13 |
| RCSB (through `rcsb-downloader`) | true external | live download of three complexes and three ideal SDFs per run; opt-in tier only, never CI |
| RDKit (`AssignBondOrdersFromTemplate`, `CalcRMS`) | in-process | called directly in `tools/redocking.py`; no port |
| Filesystem (shared cache volume, temp dirs) | local-substitutable | used directly |
| Docker CLI / compose | local tooling | through Stage 1's `ThrowawayStack`; unchanged |

### Level check (does this stage fire an A0 trigger?)
No. No new deployed part, no new inbound adapter, no new use case — the stage adds a test tier and
a dev-profile container that runs existing code. The project stays L3; `docs/architecture.md` needs
only the new tier and the `chem-runner` service in its tooling section.

### Data shapes and contract changes
None. The tier reads fields the tool contracts already publish: `prepare_proteins`'
`conversion_method`, `charges`, `ph_method`, `dropped_residues`, `preparation_version`,
`prepared_proteins[].pdbqt_path`; `prepare_ligands`' `conversion_method`, `ph_applied`,
`rotatable_bonds`, `prepared_ligands[].pdbqt_path`; `run_docking`'s `results[].modes[].affinity`
and `output_path`; `convert_docked_poses`' `conversion_method` and `sdf_path`. It becomes a second
consumer of those fields, which Stage 14 must keep when it writes the contracts; no field changes
here, so no compatibility review is scheduled.

New committed data: `docs/benchmarks/redocking_baseline.json` (format above) — a repository file,
not an interchange contract.

### Files
New:
- `tools/redocking.py` — the extraction, box, skeleton, RMSD and baseline-comparison functions
  above. In `tools/` because it is validation tooling (M4) that must import inside the
  ligand-preparer image, where only `common/` and `services/ligand_preparer/` exist.
- `tests/validation/__init__.py`, `tests/validation/test_redocking.py` — the host launcher plus
  the per-complex tests that run inside the container.
- `tests/test_redocking_tools.py` — host-tier unit tests of the pure functions.
- `tests/validation/test_redocking_chemistry.py` — chemistry-tier tests of the RDKit functions
  against committed fixtures, gated by `importorskip("rdkit")` and run with `--fail-on-skip` in the
  CI `chemistry` job, as that job's other files are.
- `tests/fixtures/redocking/BEN_instance.pdb`, `tests/fixtures/redocking/BEN_ideal.sdf` — a small
  symmetric ligand (9 heavy atoms, from 3PTB) for the extraction and symmetry-RMSD seams. The
  complex itself is not in the validation set; the ligand files are a fixture.
- `docs/benchmarks/redocking_baseline.json`, `docs/benchmarks/redocking.md`.

Changed:
- `docker-compose.yml`, `docker/compose.harness.yml` — the `chem-runner` service. No change to
  `tools/stack_harness.py`: `ThrowawayStack.run()` takes any service name (only the started
  services and `url()` are checked against `PORTS`), which is how the `docker` tier already runs
  `script-runner`.
- `CLAUDE.md` — the validation-tier command, and `tests/acceptance/5/test_stage5_rmsd_chemistry.py`
  plus `tests/validation/test_redocking_chemistry.py` added to the chemistry-tier file list, so the
  RDKit seams run in the CI `chemistry` job.
- `GLOSSARY.md` — a **Redocking validation** entry, because **Redock** already means a rerun from
  the dock step and the two senses would otherwise collide.
- `docs/architecture.md` — the tier and the new service in the tooling section.
- `docs/plan.md` — the dated decisions, the CF-2 row's complex list, the stage table.

### Test seams (unit, contract/integration, live, evals)
Approving this design confirms these seams for `tdd`.

1. **Pure functions, host tier** (`tests/test_redocking_tools.py`): `crystal_ligand_block`,
   `docking_box`, `centre_and_extent` (on a stub conformer), `affinity_finding`, `load_baseline`.
   *Catches*: column mis-slicing, a hydrogen that survives extraction (measured: 6W63's X77 carries
   32 explicit H in the PDB entry), the wrong chain or residue picked when a component appears
   twice, box arithmetic, tolerance arithmetic, a malformed or incomplete baseline file.
   *Misses*: everything chemical and everything about the services.
2. **RDKit functions, chemistry tier** (`tests/validation/test_redocking_chemistry.py`, in
   `mcp-ligand-preparer`): `crystal_ligand` on the BEN fixture (template 9 heavy atoms after
   `RemoveAllHs`, instance 9 — a mismatch raises `RedockingSetupError`), `heavy_skeleton` on a
   charged versus neutral copy, `best_pose_rmsd` as self-RMSD 0.0 on a rotated copy and the exact
   shift on a translated copy, and order-invariance on the symmetric amidine.
   *Catches*: template/instance mismatch, a protonation difference breaking the atom match, an
   RMSD that is not symmetry-corrected, an RMSD computed *with* alignment (which would pass a pose
   docked outside the pocket).
   *Misses*: whether the real pipeline produces a pose at all; docking quality.
3. **Live validation tier** (`tests/validation/test_redocking.py`, `-m validation`): the full
   per-complex workflow against the throwaway stack, with the preparation-path assertions, the
   RMSD gates and the baseline comparison.
   *Catches*: a preparation regression that drops a complex onto the fallback writer (measured
   today on 3PTB and 3ERT), a docking-quality regression, affinity drift, a pose-conversion
   fallback to OpenBabel, a run over budget.
   *Misses*: the orchestrator, the job folder, the CLI and both GUIs — it calls the services
   directly, so nothing here proves the front ends dock the same way; and with one repeat per
   algorithm it cannot distinguish search noise from a real shift (the committed spreads from three
   design repeats are what the tolerances rest on).
4. **Isolation seam, host side** (same file, around the launcher): the created project name starts
   with `dockingtest-`; `docker ps` ids and start times of `mcp-*` containers, and the mtimes under
   `orchestrator_output/` and `cache/`, are unchanged across the run.
   *Catches*: a harness change that reuses the owner's project, publishes a fixed port, or
   bind-mounts the repository's output folders.
   *Misses*: anything the owner's stack does to itself while the tier runs (so the check compares
   container identity and start time, not logs or volume contents).

Mutation testing at close (Full profile) runs on `tools/redocking.py`.

### Dependencies added (with reasons)
None. RDKit, Meeko and the services are already in the ligand-preparer image; `AssignBondOrdersFromTemplate`
and `rdMolAlign.CalcRMS` are RDKit functions, not new packages.

### Risks and open questions
- **The gate is a best-of-three, so it is weaker than "every run reproduces the pose".** That is
  what a seedless stochastic search can promise: at the measured ~1-in-5 per-run miss rate, a
  median-of-three gate would redden about one complex in nine, a single-run gate one in five. The
  recorded median and the affinity tolerance are what catch a real regression; the gate catches a
  method that can no longer find the pose at all. Residual flake: about 0.8% per complex, ~2% per
  run. Exposing Vina's `--seed` (Future Work) would allow a deterministic gate later.
- **PSO affinity noise.** The spread among runs that found the pose was ≤ 0.8 kcal/mol; a failed
  search drops the affinity 1.5–2.3 kcal/mol (1HSG −8.7 against a median of −10.3), which is why
  the tolerance is ±1.0 on the median rather than on a single run (owner, 2026-12-04).
- **Vina's ranking on 6W63.** Its top-ranked X77 pose sits 6.2 Å away in 8 of 10 design runs, at an
  unchanged affinity; recorded, not gated (owner, 2026-12-04). If a later stage wants a gated Vina
  number on this complex it needs a different complex or a scoring change, both outside this
  stage. Measured again while closing: the best of its nine modes, 1.1–1.7 Å across the ten design
  runs, came back as 4.5 Å in one later run, so the fallback number is no steadier than the
  top-ranked one. Both are in the report (`rmsd`, `rmsd_best_mode`).
- **A stale `DOCKING_IMAGE_TAG`.** Measured during this design: the owner's `latest` images are from 2026-11-10,
  predate Stage 2, and produce `manual_rigid` receptors and +30 to +63 kcal/mol PSO affinities. The
  preparation-path and `preparation_version` assertions turn that into an immediate, legible
  failure, and `docs/benchmarks/redocking.md` says to build the tag first.
- **RCSB availability.** A download failure fails the tier; it is opt-in and never in CI, so it
  cannot redden a normal run.
- **Meeko pose round trip.** `convert_docked_poses` may fall back to OpenBabel, which would change
  the bond orders the RMSD match depends on; the tier asserts `conversion_method: "meeko"`.
- **A stale aligned-RMSD number.** The first draft of this design used `GetBestRMS`, and its
  measured table was optimistic throughout (1HSG 0.394 Å aligned against 0.488 Å in place; 6W63's
  Vina pose 1.909 Å aligned against 6.201 Å in place). Every number in this design is in place. The
  acceptance-author found that defect in the design before any code was written.
- No open questions. The five forks this design found — 6LU7's covalently bound six-residue N3
  ligand, 3PTB's insertion-code receptor fallback, the gate statistic, the Vina ranking on 6W63 and
  the affinity tolerance — were decided by the owner on 2026-12-03 and 2026-12-04 (see
  `docs/plan.md`), and the two fallback findings are filed in `.scratch/stage5-findings/issues/`.

Design approved 2026-12-04 (no changes requested).

## Spec tests (written by the acceptance-author, frozen at approval)
- Acceptance: [acceptance.md](acceptance.md) and `tests/acceptance/5/`
- Characterisation: not needed (new tier, no behaviour change)
- Port contract suite: not needed (no port added; Stage 13 owns the tool-call port)
- Eval set: this stage's validation set is the eval tier for docking quality; threshold 2.0 Å
  in-place best-pose RMSD on all three complexes, best of three repeats of the default PSO search

## Close report

## Acceptance findings

## Delivered
