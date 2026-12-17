"""Unit tests for `common.path_confinement` beyond the stage's acceptance checks: the shapes an
argument may take, and which argument a call spanning two work folders names."""

from __future__ import annotations

import pytest

from common.path_confinement import NOT_A_STRING, NOT_ENTRIES, SECOND_FOLDER, PathRefused, confine

PATHS = ("output_dir", "inputs", "items[].path")


@pytest.fixture
def roots(tmp_path):
    root = tmp_path / "roots"
    (root / "job_a").mkdir(parents=True)
    (root / "job_b").mkdir(parents=True)
    return root


def test_the_refusal_message_names_the_argument_and_the_reason(tmp_path, roots):
    with pytest.raises(PathRefused) as caught:
        confine({"output_dir": str(tmp_path / "elsewhere")}, PATHS, [roots])

    assert str(caught.value).startswith("output_dir: ")
    assert "work folder" in str(caught.value)


def test_a_relative_path_is_refused_for_not_being_absolute(roots):
    with pytest.raises(PathRefused) as caught:
        confine({"output_dir": "job_a/out"}, PATHS, [roots])

    assert "absolute" in caught.value.reason


def test_an_empty_string_is_refused(roots):
    with pytest.raises(PathRefused) as caught:
        confine({"output_dir": ""}, PATHS, [roots])

    assert caught.value.argument == "output_dir"


def test_null_is_left_to_the_tool_like_an_omitted_argument(roots):
    assert confine({"output_dir": None, "inputs": [str(roots / "job_a" / "x")]}, PATHS, [roots]) is None


def test_an_entry_without_the_field_is_skipped(roots):
    arguments = {"items": [{"name": "no path"}, {"path": str(roots / "job_a" / "x")}]}

    assert confine(arguments, PATHS, [roots]) is None


@pytest.mark.parametrize("items", [{"path": "/x"}, ["not an object"], "text"], ids=["object", "list-of-text", "text"])
def test_a_list_of_objects_argument_of_another_shape_is_refused(roots, items):
    with pytest.raises(PathRefused) as caught:
        confine({"items": items}, PATHS, [roots])

    assert (caught.value.argument, caught.value.reason) == ("items[].path", NOT_ENTRIES)


@pytest.mark.parametrize("value", [5, [5, "/fine"], {"path": "/x"}], ids=["number", "list-with-number", "object"])
def test_a_path_that_is_not_a_string_is_refused_naming_the_argument(roots, value):
    with pytest.raises(PathRefused) as caught:
        confine({"inputs": value}, PATHS, [roots])

    assert (caught.value.argument, caught.value.reason) == ("inputs", NOT_A_STRING)


def test_the_argument_outside_the_folder_most_paths_share_is_named(roots):
    """A call spanning two work folders names the argument whose path is the odd one out."""
    a, b = roots / "job_a", roots / "job_b"
    arguments = {"output_dir": str(b / "out"), "inputs": [str(a / "x"), str(a / "y")]}

    with pytest.raises(PathRefused) as caught:
        confine(arguments, PATHS, [roots])

    assert (caught.value.argument, caught.value.reason) == ("output_dir", SECOND_FOLDER)


def test_on_a_tie_the_later_argument_is_named(roots):
    arguments = {"output_dir": str(roots / "job_a" / "out"), "inputs": [str(roots / "job_b" / "x")]}

    with pytest.raises(PathRefused) as caught:
        confine(arguments, PATHS, [roots])

    assert caught.value.argument == "inputs"


def test_a_root_that_does_not_exist_yet_still_confines(tmp_path):
    root = tmp_path / "not_yet"

    assert confine({"output_dir": str(root / "job" / "out")}, PATHS, [root]) is None
    with pytest.raises(PathRefused):
        confine({"output_dir": str(tmp_path / "job" / "out")}, PATHS, [root])


def test_no_roots_refuses_every_path(roots):
    with pytest.raises(PathRefused):
        confine({"output_dir": str(roots / "job_a")}, PATHS, [])
