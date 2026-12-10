section: Added

- `brain ship --run --train [N]`: the merge train (`wi-brain-merge-train`). Before the one-by-one queue, the queued
  PRs that merge independently are grouped per repo and base (8 cars at most), integrated on the base's tip as GitHub
  will merge them, proved once on the train's head (the views regenerated and the store checked, the targeted tests
  `--strict`) and merged together at their own heads: no catch-up, no push and no CI run per PR. The base's tip and
  each merged tree are checked against the proved chain. A red proof bisects the train to the guilty PR, confirmed by
  a second proof (a flaky one names none); the cars before it are merged and the cars after it form the next train. A
  PR that conflicts, or whose CI has no check concluded with success (skipped or neutral only), goes one by one as
  before. `brain merge-ready --with` names the commit GitHub's merges make (`github` in `--json`).
