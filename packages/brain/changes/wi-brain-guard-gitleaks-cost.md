section: Fixes

- The commit guard no longer starts gitleaks for an index that holds no change, as in `git add x && git commit` judged
  before the add: its start alone is most of its time, and it had nothing to read (`wi-brain-guard-gitleaks-cost`).
