# Image contents depend on who checked the repo out: no eol policy on the paths images copy

Status: resolved (Stage 18, `02314dd`)
Found in: Stage 3 build, 2026-12-03, while diagnosing why EC12's four image baselines failed by
exactly 161 bytes (see `docs/stages/3/stage.md`, the 2026-12-03 acceptance amendment)
Severity: medium — the shipped images are not byte-reproducible across clones, and the working tree
is already mixed. Nothing is broken on the owner's host today, and no CI job fails.

## What happens

Nothing in `.gitattributes` covers the repository paths the Docker images copy, so with
`core.autocrlf=true` (the Git-for-Windows default, and what this repo is cloned with) a **fresh**
checkout materialises those files with CRLF, while the owner's long-lived working tree holds a mix
of CRLF and LF. The images therefore contain whatever line endings the tree they were built from
happened to have.

Measured 2026-12-03:

    git check-attr text eol -- <any image input>   ->  text=unspecified eol=unspecified

| Where | `requirements/base.txt` | Consequence |
|---|---|---|
| owner's working tree | 0 CR bytes | the `:latest`/`:stage2`/`:stage3` images were built from this |
| fresh `git worktree` on the same machine | 768 CR bytes | every `COPY` layer inflates |

Building all six images from a worktree at `stage-2-done` produced images **1–3 kB larger** than a
build of the identical commit from the main tree:

| Image | from the main tree | from a fresh worktree | Δ |
|---|---|---|---|
| `mcp-docking-base` | 1 484 423 550 | 1 484 424 760 | +1 210 |
| `mcp-rcsb-downloader` | 1 484 443 112 | 1 484 444 739 | +1 627 |
| `mcp-protein-preparer` | 1 948 145 264 | 1 948 148 072 | +2 808 |
| `mcp-moldina-runner` | 1 503 442 522 | 1 503 443 732 | +1 210 |
| `mcp-docking-ui` | 1 759 000 392 | 1 759 003 528 | +3 136 |
| `mcp-ligand-preparer` | 1 946 156 066 | 1 946 137 124 | (different source: `stage-2-done`) |

`docker history` localises every one of those differences to the `COPY` layers; the 1.33 GB apt
layer and the 36.1 MB pip layer are byte-identical in all builds.

## The working tree is itself mixed

Of the 55 tracked text files that enter the images (plus `Moldina/moldina`, correctly detected as
binary and **unaffected** — a worktree build of `mcp-moldina-runner` had byte-identical own layers,
so the binary was not mangled):

- **21 are CRLF**: all of `common/` except `pdb_geometry.py`, `services/llm_orchestrator/*` (6
  files), `services/moldina_runner/*`, `services/rcsb_downloader/server.py`, `services/__init__.py`,
  `Moldina/README.md`
- **34 are LF**: `requirements/*.txt`, `services/ligand_preparer/*`, `services/protein_preparer/*`,
  and the newer files generally

CR bytes per directory in the working tree today: `common` 874, `services/moldina_runner` 1082,
`services/llm_orchestrator` 1310, `services/rcsb_downloader` 96, `requirements` 0,
`services/protein_preparer` 0, `services/ligand_preparer` 0.

The split is by age: older modules are CRLF, anything written recently is LF.

## Why it matters

1. **The images are not reproducible.** Two people building the same commit get different bytes,
   and the difference is invisible in a diff.
2. **A Windows contributor cannot run the docker tier.** EC12's byte-exact baselines
   (`tests/acceptance/3/stage3_support.py`, `MUST_NOT_GROW`) would fail by kilobytes for a reason
   unrelated to any stage, with nothing in the failure message pointing at line endings. Stage 3's
   amendment added an own-layer check that is immune to this, but the absolute-size check is not.
3. **It blocks re-measuring an image baseline.** The honest way to re-measure EC12's baselines is to
   build the previous stage's tag in a worktree; on this platform that measurement is invalid, which
   is the one gap Stage 3's acceptance records as not covered.
4. CI is **not** affected: `actions/checkout@v4` on ubuntu leaves LF, matching the owner's images.

## Suggested fix

Add an eol policy to `.gitattributes` for the paths the images copy — `common/**`,
`requirements/*.txt`, `services/**` — as `text eol=lf`, the way `*.sh`, `.playbook/*` and
`tests/golden/**` are already pinned. `Moldina/moldina` must stay binary (no attribute, or an
explicit `-text`).

**This is not a one-line change, and that is the point of filing it rather than doing it inside
Stage 3:**

- Normalising renders 21 files differently in the working tree, so it is a real (if mechanical)
  commit touching `common/`, `services/llm_orchestrator/` and two service packages — all outside
  Stage 3's scope.
- It **changes the bytes of every image**: `common/` loses ~874 bytes, so `mcp-docking-base` and all
  five images built `FROM` it shrink, as do the service images by their own CR counts. EC12's four
  recorded baselines and the ligand-preparer's recorded baseline all move again, so the fix has to
  re-measure them — which means it should not be done while a stage is holding byte-exact image
  baselines, and it needs the owner's `/approve-fix` with a rebuild of all six images as its
  verification.
- Worth considering at the same time: whether absolute image sizes are the right way to express the
  budget at all, or whether the own-layer measurement Stage 3 added (each image against the
  `mcp-docking-base` of its own tag, both sides measured at run time) should become the primary
  check, with the absolute ceiling kept only for the ligand preparer.

## Verification the fix needs

1. `git check-attr text eol` reports `eol=lf` for every path the images copy, and `Moldina/moldina`
   is still treated as binary (`git ls-files --eol` shows `i/-text`).
2. `git ls-files --eol` shows no `w/crlf` under `common/`, `requirements/`, `services/`.
3. All six images rebuild, and a fresh `git worktree` build of the same commit produces **identical**
   sizes to a main-tree build — the check that is impossible today.
4. EC12's baselines re-measured from that build, in the same commit, with the before/after numbers
   in the message.

## Comments

- 2026-12-03, agent: filed from the Stage 3 build. The 161-byte baseline failure that led here was a
  *different* cause (the `:stage2` images were built five minutes before Stage 2's last commit to
  `common/`), already corrected by the stage's second acceptance amendment. This issue is the latent
  problem that diagnosis uncovered, and it is not blocking Stage 3: the own-layer check added by
  that amendment holds the stage's image budget without depending on line endings.
- 2026-12-17 (Stage 18): `.gitattributes` keeps `common/`, `services/` and `requirements/` at
  `text eol=lf`; the CRLF working-tree copies were re-checked out. A clean worktree's build hit
  the cache on every `COPY` step of the main tree's build (byte-identical inputs). Checked by
  `tests/acceptance/18` (A36, A37).
