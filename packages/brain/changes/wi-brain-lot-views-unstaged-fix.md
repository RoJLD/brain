section: Fixes

- `brain views --reset` puts back a view rewritten with other line endings: under `core.autocrlf` a view checked out
  with CRLF and rewritten by `brain sync` with LF was no change to `git diff HEAD`, so `--reset` left it and
  `git merge` of the default branch still stopped on it (`wi-brain-lot-views-unstaged`).
