section: Added

- `brain night add | list | remove | plan | run | digest`: lots queued in the evening run one by one overnight, each
  a headless Claude Code session (`claude -p`) on the machine's own login, with another turn while a lot reports
  `continue` under `night.restart_at` of its budget and a fresh successor for a coordinator past it; each PR held for
  the morning (merges off by default, a one-way door, the gate's refusal) or merged by `brain ship`; the run stops at
  the first failure or at the weekly quota's stop (`night.quota_stop`, 85), and writes a morning digest
  (`<BRAIN_HOME>/night/digest-<date>.json`, `v` 1). `brain night run --apply` refuses in a Claude Code session's
  shell; new config.json section `night`, owner-only (docs/night.md) (`wi-brain-night-queue-v1`).
