section: Added

- **The archive gate** (`wi-brain-archive-gate`, `wi-brain-queue-session-asks`): `brain.asks` reads, at zero token,
  the question a session still waits on from the owner (its wrap-up's ask, an open question tool, a closing question)
  from its transcript, cleared only by the owner's own message (`turnOrigin: human`, the app's reminders taken out) or
  by a later wrap-up in a turn another session's message started (a relayed answer). With config.json
  `guards.archive_waits: true` (opt-in, off by default), the guard refuses `archive_session` while its target waits on
  the owner (that question, a PR neither merged nor closed, a DDR it asked still pending), saying what waits and how
  to go on; `BRAIN_GUARD_ALLOW=owner:archive-waits` lifts it. `brain handover check` names a child's unanswered
  question and tells to detach it rather than archive it. `brain queue` lists the unanswered questions of the live
  and archived sessions of the last `--days` days (`ask-...` entries, `brain queue done` clears one) and `brain next`
  ends with them (`--json`: `session_asks`).
