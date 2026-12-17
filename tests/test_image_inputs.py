"""tools/image_inputs.py: which repository paths make up an image (its Dockerfile chain, the
locks it installs and the paths it copies), read from the build files themselves."""

from pathlib import Path

import pytest

from tools import image_inputs as ii


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture()
def repo(tmp_path):
    _write(tmp_path, "docker/base.Dockerfile",
           "FROM python:3.12-slim@sha256:" + "a" * 64 + "\n"
           "COPY requirements/base.txt /app/requirements/base.txt\n"
           "RUN pip install --require-hashes -r /app/requirements/base.txt\n"
           "COPY common/ /app/common/\n")
    _write(tmp_path, "docker/ligand_preparer.Dockerfile",
           "ARG BASE_TAG=latest\n"
           "FROM mcp-docking-base:${BASE_TAG}\n"
           "COPY requirements/ligand-preparer.txt /app/requirements/ligand-preparer.txt\n"
           "COPY --chown=appuser:appuser services/ligand_preparer/ \\\n"
           "     /app/services/ligand_preparer/\n"
           "# COPY not/this /x\n"
           "COPY services/__init__.py /app/services/__init__.py\n")
    _write(tmp_path, "docker/moldina_runner.Dockerfile",
           "FROM mcp-docking-base:${BASE_TAG}\n"
           "COPY Moldina/moldina /usr/local/bin/moldina\n")
    _write(tmp_path, "docker/test.Dockerfile",
           "ARG IMAGE\nFROM ${IMAGE}\n"
           "COPY requirements/test.txt /tmp/test.txt\n")
    return tmp_path


def _names(paths):
    return sorted(p.as_posix() for p in paths)


def test_the_base_is_its_dockerfile_its_lock_and_its_code(repo):
    assert _names(ii.image_inputs("mcp-docking-base", root=repo)) == [
        ".dockerignore", ".gitattributes", "common", "docker/base.Dockerfile", "requirements/base.txt",
    ]


def test_a_service_image_follows_from_into_the_base(repo):
    assert _names(ii.image_inputs("mcp-ligand-preparer", root=repo)) == [
        ".dockerignore",
        ".gitattributes",
        "common",
        "docker/base.Dockerfile",
        "docker/ligand_preparer.Dockerfile",
        "requirements/base.txt",
        "requirements/ligand-preparer.txt",
        "services/__init__.py",
        "services/ligand_preparer",
    ]


@pytest.mark.parametrize("image", ["mcp-docking-base", "mcp-moldina-runner", "mcp-ligand-preparer-test"])
def test_what_decides_a_copy_is_an_input_of_every_image(repo, image):
    """.dockerignore decides which files a `COPY common/` brings in, and .gitattributes the bytes
    of the copied files, so a commit to either can change every image."""
    inputs = _names(ii.image_inputs(image, root=repo))
    assert ".dockerignore" in inputs
    assert ".gitattributes" in inputs


def test_a_copied_binary_is_an_input(repo):
    assert "Moldina/moldina" in _names(ii.image_inputs("mcp-moldina-runner", root=repo))


def test_a_test_image_adds_the_overlay_and_what_it_copies(repo):
    runtime = set(_names(ii.image_inputs("mcp-ligand-preparer", root=repo)))
    test = set(_names(ii.image_inputs("mcp-ligand-preparer-test", root=repo)))

    assert test - runtime == {"docker/test.Dockerfile", "requirements/test.txt"}


def test_a_copy_from_another_build_stage_is_not_a_repository_path(repo):
    _write(repo, "docker/rcsb_downloader.Dockerfile",
           "FROM mcp-docking-base:${BASE_TAG}\n"
           "COPY --from=builder /out/bin /usr/local/bin/x\n"
           "COPY services/rcsb_downloader/ /app/services/rcsb_downloader/\n")

    names = _names(ii.image_inputs("mcp-rcsb-downloader", root=repo))

    assert "/out/bin" not in names
    assert "services/rcsb_downloader" in names


def test_a_remote_source_is_not_a_repository_path(repo):
    _write(repo, "docker/rcsb_downloader.Dockerfile",
           "FROM mcp-docking-base:${BASE_TAG}\n"
           "ADD https://example.org/x.tar.gz /tmp/\n")

    assert _names(ii.image_inputs("mcp-rcsb-downloader", root=repo)) == [
        ".dockerignore", ".gitattributes", "common", "docker/base.Dockerfile", "docker/rcsb_downloader.Dockerfile", "requirements/base.txt",
    ]


def test_every_source_of_a_copy_is_an_input_also_on_a_continuation_line(repo):
    _write(repo, "docker/rcsb_downloader.Dockerfile",
           "FROM mcp-docking-base:${BASE_TAG}\n"
           "COPY \\\n    services/rcsb_downloader/ \\\n    services/__init__.py \\\n    /app/services/\n")

    names = _names(ii.image_inputs("mcp-rcsb-downloader", root=repo))

    assert {"services/rcsb_downloader", "services/__init__.py"} <= set(names)
    assert "/app/services" not in names


def test_a_parent_named_by_digest_is_followed(repo):
    _write(repo, "docker/rcsb_downloader.Dockerfile",
           "FROM mcp-docking-base@sha256:" + "b" * 64 + "\n"
           "COPY services/rcsb_downloader/ /app/services/rcsb_downloader/\n")

    assert "docker/base.Dockerfile" in _names(ii.image_inputs("mcp-rcsb-downloader", root=repo))


def test_an_unknown_image_is_refused(repo):
    with pytest.raises(ValueError, match="mcp-nope"):
        ii.image_inputs("mcp-nope", root=repo)


def test_every_known_image_reads_from_the_real_repository():
    for image in ii.IMAGE_DOCKERFILES:
        inputs = _names(ii.image_inputs(image))
        assert ii.IMAGE_DOCKERFILES[image] in inputs
        assert "docker/base.Dockerfile" in inputs


def test_the_cli_prints_one_path_per_line_from_the_root_it_is_given(repo, capsys):
    _write(repo, "docker/base.Dockerfile", "FROM python:3.12-slim\nCOPY only/this /x\n")

    assert ii.main(["mcp-docking-base", "--root", str(repo)]) == 0

    assert capsys.readouterr().out.split() == [".dockerignore", ".gitattributes", "docker/base.Dockerfile", "only/this"]


def test_the_cli_reads_this_repository_by_default(capsys):
    assert ii.main(["mcp-docking-base"]) == 0

    assert "requirements/base.txt" in capsys.readouterr().out.split()


def test_the_cli_refuses_an_unknown_image(repo, capsys):
    assert ii.main(["mcp-nope", "--root", str(repo)]) == 2
    assert "mcp-nope" in capsys.readouterr().err


def test_the_cli_help_opens_with_the_modules_first_line(capsys):
    with pytest.raises(SystemExit) as stopped:
        ii.main(["--help"])
    assert stopped.value.code == 0
    out = " ".join(capsys.readouterr().out.split())
    assert (" Which repository paths make up an image: its Dockerfile chain, the lock files it installs "
            "positional arguments:") in out
