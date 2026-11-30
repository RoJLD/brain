section: Added

- `brain focus record`: a focus timer's session outcome (one JSON object with its `event_id`, on stdin or `@FILE`)
  appended once to the owner's focus ledger, `$BRAIN_HOME/ledger/focus/<yyyy-mm>.jsonl`, with `v` and `recorded_at`;
  `session_id`, `task_id`, `external_ref`, `started_at`, `ended_at`, `minutes`, `outcome` and `device` optional and
  typed, any other key kept as given; a replay of the same `event_id` appends nothing (`duplicate`, exit 0), even after
  a call that died between its append and its index; `--json` for the connector; `schemas/focus.schema.json`
  (`wi-brain-focus-record`).
