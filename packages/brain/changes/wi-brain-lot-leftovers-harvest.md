section: Added

- **A lot's leftovers, each named by a node** (`wi-brain-lot-leftovers-harvest`, format `leftovers/v1`): `brain
  leftovers check [PATH...] [--session ID] [--archive] [--draft] [--json]` reads a note's Left, Not done, Follow-up
  and For whoever continues sections and lists each point that names no existing node of the registered stores (nor a
  prop it claims set, `<id> props.<key>`), is not `now` or `none`; `--draft` prints a `brain item add` to review per
  point. `brain leftovers line NOTE` prints a report's first line (`Left: wi-a, now (1)` or `Left: none`), `brain
  leftovers sweep` checks a coordinator's whole notes folder. The close-item procedure ends a lot's note with a
  `## Left` section in that format and its report with that line. Opt-in, config.json `guards.archive_leftovers:
  "refuse"` (or `"ask"`): the guard refuses an `archive_session` (or asks the owner's card) while a note its target
  wrote leaves a point to no item; `BRAIN_GUARD_ALLOW=owner:archive-leftovers` lifts it. The config schema also
  declares `guards.archive_waits`, which 0.10.0 read but its schema refused, so the archive gate can be turned on
  (`wi-brain-archive-waits-schema`).
