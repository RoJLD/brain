section: Fixes

- `brain views --write --commit` no longer reports « 0 file(s) changed » and commits nothing after a run whose check
  failed: each run keeps the files it wrote, with their digest, in the worktree's git folder, and the next run commits
  those still as it left them (`wi-brain-views-single-writer`).
