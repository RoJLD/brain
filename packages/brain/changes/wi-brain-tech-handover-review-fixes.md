section: Fixes

- A `revisit_when` `above:N`/`below:N` on an Assumption with a measure check reads that measure now, even once `brain
  tech measure --write` recorded a value on it: it read the recorded value of an earlier day. A measure that cannot be
  read now reads unknown. `brain tech measure` and `brain tech triggers` refuse a `--today` that is not a real day
  written YYYY-MM-DD, as `brain decision premise eval` and `brain adr revisit` do (both now refuse `20260601` on every
  Python too).
  `brain handover check`, where the app's files are on another machine, no longer reads a child with a recorded
  SessionEnd as archived: the app resumes an ended session on a message, so the child blocks and its advice says to
  read its state where the app runs. The master's 70 % notice no longer offers room for more children once its
  hand-over threshold is passed. `brain coverage`, `brain merge-ready --with ... --test`, `brain release verify` and
  `brain ship` keep pytest's temp root out of a shared `/tmp`, as `brain test` does (`wi-brain-tech-handover-review-fixes`).
