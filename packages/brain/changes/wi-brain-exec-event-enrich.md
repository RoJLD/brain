section: Added

- Each Python run's exec event says who ran it and what it cost the machine (`wi-brain-exec-event-enrich`):
  `session_id` (the agent session's), `ppid`, `cpu_time_s` (the process's own CPU seconds) and `peak_rss_mb` (its
  peak resident memory), read once at the run's end. Four optional keys of `event.schema.json`, still `v: 1`: an
  older engine reports them as unknown and reads the run, and a reader takes a missing one as unknown, never 0. The
  read costs ~12 ms on Windows, shown in a hook's `usage` step and kept out of `duration_s`.
