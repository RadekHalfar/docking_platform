#!/usr/bin/env python3
"""The image test tiers: which test image each runs in, with which pytest arguments and files.

Some of this suite's tests need a library that lives in one service image only — RDKit and Meeko
in the ligand preparer, pdb2pqr and PROPKA in the protein preparer, NiceGUI and plotly in the UI
image — so they run inside that image's `-test` image rather than on the host. This module is the
one place that records which files those are, so CI (`.github/workflows/tests.yml`), CLAUDE.md's
tier bullets, `docs/DOCKER_DEPLOYMENT.md` and `tools/mutate.sh` cannot drift apart; a test fails
when they do.

    python3 tools/tiers.py files <tier>              # the tier's test files, one per line
    python3 tools/tiers.py image <tier> [--tag T]    # its test image
    python3 tools/tiers.py command <tier> --tag T    # the whole `docker run ... pytest` command
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, NamedTuple, Sequence, Tuple

REPO = Path(__file__).resolve().parent.parent
#: Where the repository is mounted in every tier's container, read-only.
WORKSPACE = "/workspace"


class Tier(NamedTuple):
    """One image tier: its name, its test image (no tag), and what pytest runs there.

    *env* holds `NAME=value` pairs the container needs; *pytest_args* are passed before the
    files, and *files* are paths relative to the repository root (globs allowed, as pytest and
    the shell both expand them).
    """

    name: str
    image: str
    pytest_args: Tuple[str, ...]
    files: Tuple[str, ...]
    env: Tuple[str, ...] = ()


#: `--fail-on-skip` is what makes a tier a check: a missing library must redden the run, not skip
#: it. The GUI tier reads `ui_nice/pytest.ini` (NiceGUI's own settings), which moves pytest's
#: rootdir into `ui_nice/`, so `--confcutdir` is what keeps the repository's root `conftest.py`,
#: and with it the playbook spec gate, in the run.
TIERS: Dict[str, Tier] = {
    "gui": Tier(
        name="gui",
        image="mcp-docking-ui-test",
        pytest_args=("-c", "ui_nice/pytest.ini", "--confcutdir", WORKSPACE,
                     "-p", "no:cacheprovider", "--fail-on-skip"),
        files=(
            # Named one by one, not as `tests/test_nicegui_*.py`: `command()` starts docker
            # without a shell, and pytest does not expand a glob of its own.
            "tests/test_nicegui_box_picker.py",
            "tests/test_nicegui_chat.py",
            "tests/test_nicegui_layout.py",
            "tests/test_nicegui_results.py",
            "tests/test_nicegui_sessions.py",
            "tests/test_nicegui_settings.py",
            "tests/test_nicegui_setup.py",
            "tests/test_ui_comparison.py",
            "tests/test_ui_results_rendering.py",
            "tests/acceptance/2/test_stage2_comparison_warning.py",
            "tests/acceptance/3/test_stage3_comparison_warning.py",
            "tests/acceptance/6/test_stage6_gui_load.py",
            "tests/acceptance/6b/test_stage6b_gui.py",
            "tests/acceptance/7/test_stage7_gui.py",
            "tests/acceptance/12b/test_stage12b_gui.py",
            "tests/acceptance/16/test_stage16_gui.py",
            "tests/acceptance/17/test_stage17_gui.py",
            "tests/acceptance/23/test_stage23_gui.py",
        ),
    ),
    "chemistry": Tier(
        name="chemistry",
        image="mcp-ligand-preparer-test",
        pytest_args=("-p", "no:cacheprovider", "--fail-on-skip"),
        files=(
            "tests/test_ligand_preparer.py",
            "tests/test_protein_preparer.py",
            "tests/test_mcp_contract.py",
            "tests/test_integration.py",
            "tests/test_ligand_chemistry.py",
            "tests/acceptance/3/test_stage3_ligand_chemistry.py",
            "tests/acceptance/3/test_stage3_pose_conversion.py",
            "tests/characterization/3",
            "tests/test_redocking_chemistry.py",
            "tests/acceptance/5/test_stage5_rmsd_chemistry.py",
            "tests/acceptance/12b/test_stage12b_pose_conversion.py",
            "tests/acceptance/21/test_stage21_pose_tags_chemistry.py",
            "tests/acceptance/24/test_stage24_sdf_records_chemistry.py",
        ),
    ),
    "receptor": Tier(
        name="receptor",
        image="mcp-protein-preparer-test",
        pytest_args=("-p", "no:cacheprovider", "--fail-on-skip"),
        files=(
            "tests/acceptance/2/test_stage2_receptor_chemistry.py",
            "tests/acceptance/28/test_stage28_receptor_chemistry.py",
            "tests/characterization/2",
            "tests/test_protein_preparer.py",
        ),
    ),
    "real-dock": Tier(
        name="real-dock",
        image="mcp-ligand-preparer-test",
        pytest_args=("-m", "image", "-p", "no:cacheprovider"),
        files=("tests/test_real_docking.py",
                 "tests/acceptance/27/test_stage27_reproducible_poses.py"),
        env=(f"MOLDINA_PATH={WORKSPACE}/Moldina/moldina",),
    ),
}


def image(tier: str, tag: str | None = None) -> str:
    """The tier's test image, with *tag* when one is given."""
    name = TIERS[tier].image
    return f"{name}:{tag}" if tag else name


def command(tier: str, tag: str) -> list[str]:
    """The `docker run` that runs *tier* in its `-test` image at *tag*.

    The repository is mounted read-only, so a tier can never write into the working tree, and
    `PYTHONPATH` makes its packages importable from the mount rather than from an install.
    """
    entry = TIERS[tier]
    argv = ["docker", "run", "--rm",
            "-v", f"{REPO.as_posix()}:{WORKSPACE}:ro",
            "-w", WORKSPACE,
            "-e", f"PYTHONPATH={WORKSPACE}"]
    for variable in entry.env:
        argv += ["-e", variable]
    argv += [image(tier, tag), "python", "-m", "pytest", *entry.pytest_args, *entry.files]
    return argv


def _tier(parser: argparse.ArgumentParser, name: str) -> str:
    if name not in TIERS:
        parser.error(f"unknown tier {name!r}; the tiers are: {', '.join(TIERS)}")
    return name


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tools/tiers.py",
        description="The image test tiers: their images, pytest arguments and test files.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    for verb, needs_tag in (("files", False), ("image", False), ("command", True)):
        sub = verbs.add_parser(verb)
        sub.add_argument("tier")
        sub.add_argument("--tag", required=needs_tag, default=None,
                         help="the image tag to run (e.g. latest)")

    args = parser.parse_args(argv)
    tier = _tier(parser, args.tier)
    if args.verb == "files":
        print("\n".join(TIERS[tier].files))
    elif args.verb == "image":
        print(image(tier, args.tag))
    else:
        print(" ".join(command(tier, args.tag)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
