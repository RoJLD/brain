section: Added

- `brain night add | list | remove | plan | run | digest`: lots queued in the evening run one by one overnight, each
  a headless Claude Code session (`claude -p`) on the machine's own login, with another turn while a lot reports
  `continue` under `night.restart_at` of its budget and a fresh successor for a coordinator past it. Only the lot's
  own PRs are gated: held for the morning (merges off by default, a repo outside `night.repos`, a one-way door, an
  unfinished lot, the gate's refusal, not the merger machine) or merged one at a time (`brain merge-ready`, then
  `gh pr merge --match-head-commit`; never `brain ship --run`). The run stops at the first failure or at the weekly
  quota's stop (`night.quota_stop`, 85: the evening's reading plus the night's own spend; unknown stops it too), and
  writes a morning digest after each lot (`<BRAIN_HOME>/night/digest-<run id>.json`, `v` 1). `brain night run
  --apply` is an owner gesture the guard refuses to a session (category `arming`, automation id `night-run`); new
  config.json section `night`, owner-only (docs/night.md) (`wi-brain-night-queue-v1`).
