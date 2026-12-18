# The installer's docker-tier test leaves its image on the host

Status: open (low)
Found in: review R7, 2026-12-18 (stage-reviewer R7-12)

`tests/docker_stub.py` `run_installer_in_container` builds `dockingtest-installer-cli:29.10.2`
(the `docker:29.10.2-cli` image by digest plus `apk add python3`) and never removes it, and the
`apk add` is unpinned. Every docker-tier run keeps or refreshes the image.

Observed: by reading the code; the docker tier was not run in the review.

Recommendation: treat it as a named cache (the tag carries the version) and document it in
`tests/docker_stub.py`, or remove it in a fixture finaliser; pin the `python3` apk version with
the next change to the stub.

## Comments
