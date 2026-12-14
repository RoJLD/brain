section: Added

- `brain modes show [MODE] [--json]`: the run modes (auto, night, objective) of the new owner-only config.json
  section `run_modes`, each with its session cap (shown, not enforced; never above `usage.guard.sessions`), quota
  stop (default 85 %), hand-over threshold (default 80 % of the context budget) and its merges made without a per-PR
  word, per repo with their conditions, each value with its source. `brain usage quota`'s advice reads the quota stop
  of the mode in force (a stop the mode sets, reached now: open no new wave), `brain brief`'s checkpoint line its
  hand-over threshold, and the night queue `run_modes.night`'s values over `night.quota_stop` and
  `night.restart_at`; without `run_modes` every value and advice is today's (`wi-brain-run-modes-settings`).
