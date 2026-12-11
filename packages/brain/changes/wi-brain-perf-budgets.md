section: Added

- A bench in the repo, `python -m brain.perfbench [--root REPO --item ID] [--imports] [--check] [--json]`: brain
  --version, the guard hook (`guard.sh` on a shell call and an Edit) and the read commands (`item show`, `next`,
  `queue`), each a fresh process run N times after a cold run, their p50 and p95 against the budgets (the guard hook
  under 100 ms p95, a read command under 300 ms); a case whose command fails never passes. `tests/test_perf_imports.py`
  fails when a heavy module comes back into brain --version, a command's start or run, or the guard hook's imports
  (the modules loaded, no wall clock). A command keeps the YAML memo on disk in `<BRAIN_HOME>/cache/yaml` for its
  run, for the files of class private or below only (`brain.yamlcache`: config.json's classes, a worktree classed as
  its main checkout, the projects' floors; fail closed), the folder bounded at 256 MiB: `brain item show` 3.0 s to
  2.4 s, `brain next` 3.6 s to 2.8 s, `brain queue` 3.0 s to 2.5 s p50 on the measuring machine, the confidential
  records still parsed on each run; the read commands and the guard hook still break their budgets,
  docs/performance.md says why and what comes next (`wi-brain-perf-budgets`).
