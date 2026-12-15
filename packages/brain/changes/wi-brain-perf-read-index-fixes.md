section: Fixes

- The YAML cache's class check no longer builds every parent of each file (about a second per read on Windows): it
  is made once per folder, with the same answers; a tenant's class wins a tie with confidential. `brain next` and
  `brain queue` read each project's DDRs once, a session transcript without a denial marker is never parsed, and the
  git runs they need are made side by side; `brain item show` parses only the DDRs whose files hold the item's id
  when their snapshot cannot be kept. `python -m brain.perfbench` reads a command's output as UTF-8 (a French title
  under a Windows code page no longer raises in its reader threads) and has an `items` case
  (`wi-brain-perf-budgets`).
