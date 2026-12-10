section: Fixes

- `brain brief` in a session another one started no longer names that session as its own coordinator: a brief of
  the session's own task (an item its first prompt names, as when a lot refreshes its brief) names the parent, read
  from the app's file of the session, its SessionStart event, else the token ledger's brief hash with the
  transcripts written since the session started read again in memory (never saved; a Linux host the desktop app
  drives has no app file); with the parent unknown there, no coordinator and the reason, never the session's own
  id. A brief of another item still names the session that runs it, which coordinates that lot. `brain sessions
  self --parent` prints the parent's id, exit 1 when none is known (`brain.sessions.parent_of`,
  `brain.usage.fresh_rows`, `brain.brief.default_coordinator`, tests; `wi-brain-brief-self-coordinator`).
