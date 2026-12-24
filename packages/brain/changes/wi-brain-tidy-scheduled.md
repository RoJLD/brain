section: Added

- `brain tidy --all --apply` is ready to run each hour by itself: README.md (« The temp folders ») gives the registry's
  `schedules:` entry, `tidy-hourly`, which the owner arms with `brain schedule install --apply`. Each apply, by hand or
  by the task, appends what it removed, kept at its last look or failed to remove to `<BRAIN_HOME>/ledger/tidy.log`
  (three months kept). Just before each removal it looks again: a worktree whose HEAD moved or that a process entered,
  a temp folder written in since the plan, stay (`wi-brain-tidy-scheduled`).
