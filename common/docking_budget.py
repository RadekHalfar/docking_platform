"""How long a docking call may take: the one place the time budget of a dock lives.

The orchestrator's HTTP timeout for ``run_docking`` and moldina-runner's refusal of a co-dock
call that would outlast its own tool-runtime limit both read these functions, so the client's
timeout and the server's refusal cannot disagree.
"""

import math

# The floor of any dock call's budget (seconds).
MIN_CALL_SECONDS = 300
# One PSO ligand's budget; measured 2-3 s per ligand, and PSO ignores exhaustiveness.
PSO_LIGAND_SECONDS = 120
# Vina's Monte Carlo search grows with exhaustiveness: this much per unit.
VINA_SECONDS_PER_EXHAUSTIVENESS = 30


def per_ligand_seconds(algorithm: str, exhaustiveness: int) -> int:
    """One ligand's budget in one invocation: 120 s for PSO; for Vina 30 s per exhaustiveness
    unit (240 s at the default 8; measured ~62-106 s per ligand alone), never below PSO's."""
    if algorithm == "vina":
        return max(PSO_LIGAND_SECONDS, VINA_SECONDS_PER_EXHAUSTIVENESS * max(1, int(exhaustiveness)))
    return PSO_LIGAND_SECONDS


def co_dock_seconds(ligands: int, algorithm: str, exhaustiveness: int) -> int:
    """The budget of one co-dock invocation holding *ligands* ligands in one Docking box.

    ``max(300, per_ligand x n^2)`` for the PSO search and ``max(300, per_ligand x n^3)`` for
    Vina, as the two searches were measured to grow (6lu7, ATP, 24 A box, population 50, one
    host, 2026-12-09): PSO took 3 s for one copy, 7 s for two and 28 s for four; Vina at
    exhaustiveness 8 took 33.7 s for one copy and 1008 s for two. The estimate is a generous
    bound, not a model: it allows 1920 s for two Vina copies (1.9x the 1008 s measured) and for
    four PSO copies (68x the 28 s measured). A co-dock call is one process, so it gets no
    parallelism credit.
    """
    if ligands < 1:
        raise ValueError(f"a dock needs at least one ligand, got {ligands}")
    power = 3 if algorithm == "vina" else 2
    return max(MIN_CALL_SECONDS, per_ligand_seconds(algorithm, exhaustiveness) * ligands ** power)


def screening_seconds(ligands: int, workers: int, algorithm: str, exhaustiveness: int) -> int:
    """The budget of a call docking *ligands* ligands one invocation each, *workers* at a time.

    No credit is given for cpu > 1: Vina is CPU-bound, so splitting the quota into fewer,
    multi-CPU workers does not shorten the batch, and the server may clamp workers below the
    number asked for.
    """
    per_ligand = per_ligand_seconds(algorithm, exhaustiveness)
    return max(MIN_CALL_SECONDS, math.ceil(per_ligand * ligands / max(1, workers)))
