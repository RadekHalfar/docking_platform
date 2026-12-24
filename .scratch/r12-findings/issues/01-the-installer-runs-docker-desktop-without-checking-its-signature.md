# The installer runs the downloaded Docker Desktop installer without checking its signature

Status: open (needs triage)
Severity: low
Found in: review R12 (R12-26), 2026-12-24, by reading the code (security pass).

## Evidence
On Windows and macOS `install_docker` (`installer/install.py`, the `_download_and_verify` path)
runs the downloaded Docker Desktop installer after a size check and a printed SHA-256 only. A hash
pin is impossible (Docker's installers are versioned upstream, SEC-04), but both are signed by
Docker Inc., and the signature is not checked. A TLS-intercepting proxy with a trusted corporate CA,
or a compromised CDN path, could hand over a different installer that then runs with
administrator rights.

## Recommendation
Before running it: `Get-AuthenticodeSignature` (status Valid, signer Docker Inc) on Windows;
`codesign --verify --deep` and `spctl -a` on the mounted `Docker.app` on macOS. Neither branch can
be exercised on the review host, so it needs the owner's Windows and macOS runs. Check whether
`tests/acceptance/19/test_stage19_installer.py`'s subprocess expectations need `/amend-acceptance 19`.
