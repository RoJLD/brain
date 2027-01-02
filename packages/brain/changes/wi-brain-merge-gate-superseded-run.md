section: Fixes

- `brain merge-ready` no longer blocks for good on an old red CI run of a commit: a failed check is left out once a later
  run on the same commit has the same check green, and awaited while that one runs. A later run that skipped it answers
  nothing (`wi-brain-merge-gate-superseded-run`).
