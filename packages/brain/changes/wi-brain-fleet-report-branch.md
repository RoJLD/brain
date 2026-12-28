section: Added

- The seat stream carries a machine's lifecycle reports beside its streams: `brain.stream.put_report` appends a
  `lifecycle.report/v1` document to `reports/<brick>.jsonl` on the machine's own branch, and `brain.stream.reports`
  reads the newest report of each brick of every machine after a fetch. A report that says what the last one said is
  written again once a day at most; a line that is no report this engine reads is said and never taken for one; a
  report that names another machine or another brick is refused. No command writes or shows them yet
  (`wi-brain-fleet-report-branch`).
