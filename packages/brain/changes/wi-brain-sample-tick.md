section: Added

- `brain sample --tick` (`wi-brain-sample-tick`) keeps the machine's history: one sample over the minute since the last
  tick, appended to `<BRAIN_HOME>/ledger/machine-<yyyy-mm-dd>.jsonl`, every process counted once under its owner (a
  session, a suite, an MCP server, a brain command, Docker, the top programs by name) and no command line written. The
  Brain's sizes once a day; 30 days of samples, gzipped past two days, then one line an hour (new format `sample-hour`, v 1) kept for good. It is run by
  a scheduled task the owner declares and applies (`machine-sampler: {command: sample --tick, every: 1m}`); nothing is
  armed by the upgrade. `brain alerts` warns (`sampler:silent`) when an installed sampler stopped, `brain schedule list`
  shows it, and the bench has a `sample-tick` case (at most 2 % of a core).
- `brain.resources` no longer imports the queue, the costs and the guards at its start: half a second less for `brain
  sample`.
