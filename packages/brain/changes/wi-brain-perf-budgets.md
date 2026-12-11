section: Added

- A bench in the repo, `python -m brain.perfbench [--root REPO --item ID] [--imports] [--check] [--json]`: brain
  --version, the guard hook (`guard.sh` on a shell call and an Edit) and the read commands (`item show`, `next`,
  `queue`), each a fresh process run N times after a cold run, their p50 and p95 against the budgets (the guard hook
  under 100 ms p95, a read command under 300 ms). `tests/test_perf_imports.py` fails when a heavy module comes back
  into brain --version, a command's start or the guard hook's imports (the modules loaded, no wall clock). A command
  keeps the YAML memo on disk in `<BRAIN_HOME>/cache/yaml` for its run, so a read parses only the store files changed
  since: `brain item show` 3.5 s to 1.0 s, `brain next` 4.6 s to 2.2 s, `brain queue` 3.9 s to 1.7 s p50 on the
  measuring machine; the read commands and the guard hook still break their budgets, docs/performance.md says why and
  what comes next (`wi-brain-perf-budgets`).
