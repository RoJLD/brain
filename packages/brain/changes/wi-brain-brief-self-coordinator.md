section: Fixes

- `brain brief` in a lot no longer names the lot itself as its coordinator: a lot that briefs its own task (the
  item on its task's first line, as when it refreshes its brief) and started no session itself names its live
  parent, read from the app's file of the session, its SessionStart event, else the token ledger's brief hash with
  the transcripts written since the session started read again in memory (never saved; a Linux host the desktop app
  drives remotely has no app file). Never a dead or detached link: none for a session the app detached (a
  hand-over's successor) nor for one whose parent is archived or ended; the brief then names the session itself,
  with a warning for such a lot, as when its task's first paragraph (after the background and the preamble lines:
  ultracode, the task class, the budget) names no item; a hand-over's task names none, so its live predecessor is
  never named. A coordinator, a relay that started sessions and a brief of another
  item still name the session that runs it. `brain sessions self --parent` prints the live parent's id, exit 1 with
  the reason (`brain.sessions.parent_of`, `brain.usage.task_item`, `brain.usage.fresh_rows`,
  `brain.brief.default_coordinator`, tests; `wi-brain-brief-self-coordinator`).
