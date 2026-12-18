# Three frozen checks of Stages 18 and 19 pass for the wrong reason, and one shapes product code

Status: ready-for-human (each needs `/amend-acceptance 18` or `/amend-acceptance 19`)
Found in: review R7, 2026-12-18 (stage-reviewer R7-8, R7-9, R7-11; standards pass; passed-on item)

- R7-8: `tests/acceptance/18/test_stage18_images.py` `test_the_moldina_binary_finds_every_library_it_links`
  accepts any output containing "moldina". With the binary missing, docker's own "stat
  /usr/local/bin/moldina: no such file" contains it too. Fix: assert exit 0 and Moldina's banner.
- R7-9: `tests/acceptance/19/test_stage19_build_scripts.py` starts every build script from the repo
  root, so "builds from the script's folder" is only exercised under Windows PowerShell 5.1, where
  `Start-Job` starts in Documents. Under `pwsh` (Linux CI) jobs inherit the folder, and the
  sequential `Push-Location` path is never started from elsewhere. Fix: a case started from another
  folder.
- R7-11: `installer/install.py` `install_docker` keeps the empty `docking-docker-*` folder after
  each run only because the frozen A6 check reads its mode after the call. Fix: remove the folder,
  and let the fake world record the mode while the step runs.
- Standards: `tests/acceptance/3/test_stage3_images.py:157` carries "(Stage 18 drops the test
  tooling from this one)", history wording in a comment.
- Passed on: the run instructions in frozen spec docstrings (`tests/acceptance/{2,3,6,12b,16,17}/*`)
  say to run pytest in runtime images, which no longer carry pytest since Stage 18; they need the
  `-test` image.

Observed: by reading the code (stage-reviewer and standards pass); R7-8's failure scenario not run.

Recommendation: fold all five into the next amendment of each stage; none hides a product defect
today (the moldina-runner build itself now fails when the binary does not run, `80e3e03`).

## Comments
