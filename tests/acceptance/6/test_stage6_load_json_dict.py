"""Exit criterion "`load_json_dict`, three separate tests" and the error types of the public
interface (`common/file_io.py`).

    python3 -m pytest tests/acceptance/6/test_stage6_load_json_dict.py -p no:cacheprovider
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from stage6_support import deny_open

pytestmark = pytest.mark.acceptance


def _errors():
    from common.file_io import CorruptJsonError, JsonFileError, UnreadableJsonError

    return JsonFileError, CorruptJsonError, UnreadableJsonError


def test_the_error_types_form_the_promised_hierarchy():
    """Public interface: `CorruptJsonError(JsonFileError, ValueError)`,
    `UnreadableJsonError(JsonFileError, OSError)` — so the GUI's existing
    `except (OSError, ValueError)` reports both."""
    JsonFileError, CorruptJsonError, UnreadableJsonError = _errors()

    assert issubclass(CorruptJsonError, JsonFileError)
    assert issubclass(CorruptJsonError, ValueError)
    assert issubclass(UnreadableJsonError, JsonFileError)
    assert issubclass(UnreadableJsonError, OSError)
    assert issubclass(JsonFileError, Exception)


# ---------------------------------------------------------------------------
# 1. Missing
# ---------------------------------------------------------------------------

def test_a_missing_file_returns_none(tmp_path):
    """EC "`load_json_dict`": "a missing file returns `None`" (also when its folder is missing)."""
    from common.file_io import load_json_dict

    assert load_json_dict(tmp_path / "absent.json") is None
    assert load_json_dict(str(tmp_path / "absent.json")) is None
    assert load_json_dict(tmp_path / "no_such_dir" / "absent.json") is None


def test_a_valid_object_is_returned(tmp_path):
    from common.file_io import load_json_dict

    path = tmp_path / "ok.json"
    path.write_text(json.dumps({"a": [1, 2], "b": {"c": None}}), encoding="utf-8")
    assert load_json_dict(path) == {"a": [1, 2], "b": {"c": None}}


# ---------------------------------------------------------------------------
# 2. Corrupt
# ---------------------------------------------------------------------------

CORRUPT_FILES = {
    "invalid_json": b'{"current_revision": 3, "events": [',
    "empty_file": b"",
    "not_utf8": b'{"name": "\xff\xfe\xfa"}',
    "json_list": b"[1, 2, 3]",
    "json_string": b'"just a string"',
    "json_number": b"42",
    "json_null": b"null",
}


@pytest.mark.parametrize("case", sorted(CORRUPT_FILES))
def test_a_corrupt_file_raises_corrupt_json_error_with_path_and_cause(tmp_path, case):
    """EC "`load_json_dict`": "a corrupt one (invalid JSON, bytes that are not UTF-8, valid JSON
    that is not an object) raises `CorruptJsonError`"; it is a `JsonFileError` carrying
    `.path`, and a decoding failure is chained as `__cause__`."""
    from common.file_io import load_json_dict

    _JsonFileError, CorruptJsonError, _Unreadable = _errors()
    path = tmp_path / f"{case}.json"
    path.write_bytes(CORRUPT_FILES[case])

    with pytest.raises(CorruptJsonError) as caught:
        load_json_dict(path)

    err = caught.value
    assert Path(err.path) == path
    assert path.name in str(err), str(err)
    assert isinstance(err, ValueError)
    if case in ("invalid_json", "empty_file"):
        assert isinstance(err.__cause__, json.JSONDecodeError), repr(err.__cause__)
    if case == "not_utf8":
        assert isinstance(err.__cause__, UnicodeDecodeError), repr(err.__cause__)
    assert path.read_bytes() == CORRUPT_FILES[case], "load_json_dict changed the file it read"


# ---------------------------------------------------------------------------
# 3. Unreadable
# ---------------------------------------------------------------------------

def test_a_directory_raises_unreadable_json_error_with_path_and_cause(tmp_path):
    """EC "`load_json_dict`": "an unreadable one (a directory …) raises `UnreadableJsonError`",
    with the original `OSError` as `__cause__`."""
    from common.file_io import load_json_dict

    _JsonFileError, _Corrupt, UnreadableJsonError = _errors()
    path = tmp_path / "is_a_dir.json"
    path.mkdir()

    with pytest.raises(UnreadableJsonError) as caught:
        load_json_dict(path)

    err = caught.value
    assert Path(err.path) == path
    assert path.name in str(err), str(err)
    assert isinstance(err, OSError)
    assert isinstance(err.__cause__, OSError), repr(err.__cause__)
    assert not isinstance(err.__cause__, FileNotFoundError)


def test_an_injected_permission_error_raises_unreadable_json_error(tmp_path, monkeypatch):
    """EC "`load_json_dict`": "… an injected `PermissionError`" raises `UnreadableJsonError`
    with that `PermissionError` as `__cause__`."""
    from common.file_io import load_json_dict

    _JsonFileError, _Corrupt, UnreadableJsonError = _errors()
    path = tmp_path / "locked.json"
    path.write_text('{"a": 1}', encoding="utf-8")

    with monkeypatch.context() as patched:
        deny_open(patched, [path])
        with pytest.raises(UnreadableJsonError) as caught:
            load_json_dict(path)

    err = caught.value
    assert Path(err.path) == path
    assert isinstance(err.__cause__, PermissionError), repr(err.__cause__)


# ---------------------------------------------------------------------------
# load_json_dict_or_none (the tolerant variant the five readers switch to)
# ---------------------------------------------------------------------------

def test_the_tolerant_variant_returns_none_and_warns_only_for_a_bad_file(tmp_path, caplog):
    """Public interface: `load_json_dict_or_none` — "None for missing, corrupt or unreadable;
    logs a warning for the last two" (naming the path)."""
    from common.file_io import load_json_dict_or_none

    good = tmp_path / "good.json"
    good.write_text('{"a": 1}', encoding="utf-8")
    corrupt = tmp_path / "corrupt.json"
    corrupt.write_bytes(b"{nope")
    unreadable = tmp_path / "unreadable.json"
    unreadable.mkdir()

    with caplog.at_level(logging.WARNING):
        assert load_json_dict_or_none(good) == {"a": 1}
        assert load_json_dict_or_none(tmp_path / "missing.json") is None
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING], "warned for a good or missing file"

    for path in (corrupt, unreadable):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            assert load_json_dict_or_none(path) is None
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1, [r.getMessage() for r in caplog.records]
        assert path.name in warnings[0].getMessage(), warnings[0].getMessage()
