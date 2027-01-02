section: Fixes

- `brain merge-ready` no longer blocks for good on an old red CI run of a commit: a failed check is left out once a newer
  run of the same event, for the same pull request and commit, has the same check green, and awaited while that one runs.
  A newer run that skipped it answers nothing, and the gate says what it left out (`wi-brain-merge-gate-superseded-run`).
