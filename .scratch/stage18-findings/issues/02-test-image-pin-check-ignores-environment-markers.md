# Stage 18's test-image pin check reads the test lock without its environment markers

Status: open (needs triage)
Severity: low (worked around; a future marker-only pin would fail it again)
Found in: Stage 18, 2026-12-17, first `-m docker` run at `s18`.

## Evidence
- `tests/acceptance/18/test_stage18_images.py::test_the_test_image_has_pytest_and_every_plugin_the_test_lock_pins`
  expects every pin of `requirements/test.txt` installed in each Linux test image.
  `stage18_support.lock_entries` drops the `; sys_platform == 'win32'` marker, so the
  Windows-only `colorama` pin (pytest's dependency) failed all six cases.
- Stage 18 pinned `colorama` for every platform in `requirements/test.in` (pure Python, ~25 KB),
  so the check passes; any other marker-only pin a future relock adds would fail it again.

## Recommendation
At the next `/amend-acceptance 18` (or in R7's spec axis): evaluate each pin's marker for Linux
(`packaging.markers.Marker(...).evaluate({"sys_platform": "linux"})`) before expecting it
installed. Until then keep the test lock free of platform-only pins.
