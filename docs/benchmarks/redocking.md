# Redocking validation

Whether this platform's docking scores can be trusted is not a matter of opinion here: three
complexes whose answer is known are re-docked through the real services, and each pose is measured
against the crystal pose it was lifted from. The numbers live in
[`redocking_baseline.json`](redocking_baseline.json); this note says how to re-measure them and
how to read a failure.

## The validation set

| Complex | Ligand | Heavy atoms | Rotatable bonds | Why it is in the set |
|---|---|---|---|---|
| 1HSG | MK1 (indinavir) | 45 | 14 | HIV-1 protease: a large, flexible ligand, the hard case |
| 6W63 | X77 | 34 | 8 | SARS-CoV-2 Mpro: this project's own chemistry, non-covalent |
| 1STP | BTN (biotin) | 16 | 5 | Streptavidin: a small rigid ligand, the easy case |

6LU7 and 3PTB were in the first draft of the set and are not in it: 6LU7's N3 inhibitor is a
six-residue chain covalently bonded to Cys145, which this redocking measures nothing useful about,
and the set is kept at three complexes so the tier stays inside its time budget. 3PTB's receptor
does prepare on the trustworthy path: pdb2pqr writes trypsin's insertion-coded residues
184A/188A/221A into the residue-number field, and the preparer renumbers them before Meeko reads
it.

## Re-running it

```sh
./docker_build.sh --tag <tag>                                    # the numbers are per image tag
DOCKING_IMAGE_TAG=<tag> python3 -m pytest tests/validation -m validation
```

`-m validation` over the whole repository also selects the stage's acceptance launcher, which docks
a second time; `tests/validation` is the single run. `DOCKING_IMAGE_TAG` matters more than it looks:
an image tag that predates the preparation work produces receptors from the fallback writer and
affinities of **+30 to +63 kcal/mol**, so the tier asserts the preparation path and the
`preparation_version` of every run rather than trusting the tag.

Useful environment variables:

| Variable | What it does |
|---|---|
| `DOCKING_IMAGE_TAG` | which images the throwaway stack runs (default `latest`) |
| `DOCKING_VALIDATION_REPORT` | a host path to keep the measured-numbers JSON at, written pass or fail |
| `DOCKING_VALIDATION_BASELINE` | judge the run against another baseline (used to exercise a miss) |
| `DOCKING_VALIDATION_REPEATS` | PSO repeats per complex (default the baseline's `tier_repeats.moldina`, 3); the tier still requires the baseline's count, so a smaller number is for trying things out, not for a passing run |

The run brings up its own `dockingtest-<id>` compose project with its own volumes and tears it down
again; it never touches a running stack, and nothing it writes reaches `cache/` or
`orchestrator_output/`. The tier checks this itself. Around the run it records the `mcp-*`
containers' ids and start times and the mtimes of everything under those two folders, and it
fails if any of them changed.

Two more checks guard against a run that proves nothing:
- **The image tag.** The report's image tag must equal the tag the stack ran.
- **An echo.** The docked input carries the crystal coordinates, so a dock step that returned
  its input would pass every gate. The tier fails when every repeat of a run lands within
  0.05 Å of the input; every real search measured so far lands 0.25 Å or more away.

`tools/redocking_run.py` refuses to run without `DOCKING_VALIDATION_WORK`, which only the
launcher sets inside the container.

## What it costs

A full run measured **about 6 minutes** wall clock on the owner's Windows host (10 CPUs and 8 GB to
`moldina-runner`) with the owner's own stack and other compose projects running; the recorded budget
is **10 minutes** (`budget_seconds: 600`, plan Q7). Roughly: PSO docks take 1–16 s each, Vina docks
6–172 s, receptor preparation ~4 s per complex, and bringing the stack up 1–2 minutes. The budget
check times the measuring run inside `chem-runner` (the report's `elapsed_seconds`); bringing the
stack up and down is outside it.

The budget is wall clock, so it measures the host as much as the code: another CPU-hungry job on
the same machine stretches the Vina docks most, because they are the ones that use `cpu` cores.
A budget miss whose RMSD gates all held is a reason to look at what else was running (`docker
stats`) and run the tier again, not a docking regression.

## How the gates work

Three repeats of the **default PSO search** per complex, one **Vina** run.

- **Hard gate**: the best of the three PSO repeats must be within **2.0 Å in-place RMSD** of the
  crystal pose. In place means exactly that — `rdMolAlign.CalcRMS`, no superposition. An aligned
  RMSD (`GetBestRMS`) measures the conformation and ignores the position, under which a pose docked
  outside the pocket scores 0.000.
- **Why three repeats**: the search is stochastic: every repeat is docked with a seed of its own,
  as a user's dock is, and the report records the seeds it used. And it does not near-miss — it
  either finds the pose or puts it somewhere else entirely. Over five
  repeats per complex it missed once on 1HSG (5.949 Å) and once on 1STP (7.830 Å), while every
  complex's best repeat stayed under 1.3 Å. Raising `population` from 500 to 8000 shrank the
  outliers (2.17 Å, 2.07 Å) without changing how often they happen, at twice the time, so the tier
  gates the default users actually get and repeats instead. The median of the three is recorded
  beside the gate as the drift signal.
- **Vina is gated per complex**: 1HSG and 1STP at 2.0 Å, 6W63 recorded without a gate. On 6W63 Vina
  **ranks** a pose 6.19–6.23 Å from the crystal pose first in 8 of 10 runs, at exhaustiveness 8 and
  32 alike and at an affinity indistinguishable from the crystal-like pose it also finds. Its best
  of nine modes came back to 1.1–1.7 Å in all ten of those runs, but a later run measured 4.5 Å,
  so even that number is not dependable on this ligand. It is a property of the scoring and
  ranking here, not a defect in this platform, and the run records both numbers (`rmsd` and
  `rmsd_best_mode`) rather than hiding or gating either.
- **Affinity** is the soft signal: ±1.0 kcal/mol on the median of the PSO repeats, ±0.5 on the
  single Vina number. Among runs that found the pose the spread was ≤ 0.8 (PSO) and ≤ 0.31 (Vina);
  a failed search drops the affinity 1.5–2.3 kcal/mol, which is why the tolerance sits on the
  median and not on one run.

## Reading a failure

The failure message carries the measured numbers: all three repeats, the best of them and the gate
they missed. The report at `DOCKING_VALIDATION_REPORT` holds everything the run measured, including
each repeat's mode affinities and the best-of-nine-modes RMSD, which says whether a miss was the
search (no mode near the crystal pose) or the ranking (a good mode ranked below a wrong one). It
also records each algorithm's `seeds`, one per repeat, so a repeat that missed can be docked again
exactly as it ran, and `errors`, one line per complex the run could not measure.

Before anything else, re-run it once: the gate carries a residual flake of about 0.8% per complex,
and a single red run is not yet a regression.

If it misses again, the threshold is **never** relaxed to make a stage close (G2, owner's decision
2026-12-01). The options are: swap the complex for one that can carry the evidence, raise
exhaustiveness or the population within the cost budget, or accept two of three with the third
documented — and the choice is the owner's, with the measured number in hand.

An affinity outside its tolerance while the RMSD gate holds is a finding to explain, not a number
to adjust: it means the score moved while the geometry did not. Re-baselining is a deliberate act,
with the images and the `preparation_version` that produced the new numbers recorded in the
baseline's `image_tag` and `measured` fields.
