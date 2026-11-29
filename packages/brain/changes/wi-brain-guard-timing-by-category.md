section: Added

- The guard's time by category (`wi-brain-guard-timing-by-category`): each guard run's exec event names the path its
  call took, `category` (prefilter, cannot-run, edit, read, tool, remote-control, archive, shell, shell:gh, shell:git,
  shell:commit, shell:push; `brain.guards.CATEGORIES`), and the seconds of its parts of 10 ms or more, `steps` (the
  start, the config read, the parse, each check as `guard:check`, the ledger writes, the notes): two optional fields of
  the event schema, still `v: 1`. `brain perf --categories [--kills] [--propose]` (`brain.hooktiming`) shows per hook
  and category n, mean, p50, p95, p99 and max, the slow runs with their largest steps, the timeout kills from the
  transcripts filed under the category of the tool call they held (`brain.guards.category`), and a soft deadline per
  guard category (p99 x 2 within 5-30 s, as `config.json` would hold it: nothing reads it yet, the owner decides how a
  per-category budget is enforced). guard.sh's cannot-run event records Python's own exit status.
