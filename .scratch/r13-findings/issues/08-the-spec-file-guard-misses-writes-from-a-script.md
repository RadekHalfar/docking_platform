# The spec-file guard misses writes made by a script

Status: open (belongs to the playbook's hooks, outside this repository)
Severity: low (the commit hooks still see the change; the guard while editing does not)
Found in: the spec-test amendment of 2026-12-27 (stages 4 and 24).

## Evidence
Two `acceptance-author` runs edited frozen-folder files with a Python script started through Bash,
and the hook let it pass. It refused a later `sed` on the same files ("spec tests are written with
the file tools"). The authors were allowed to make the edits; the same route would be open to
anybody else.

## Proposed fix
In the playbook, not here: compare the spec folders before and after a shell command, not the
command's text.
