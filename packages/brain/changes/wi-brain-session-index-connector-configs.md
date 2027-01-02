section: Changes

- The index of the desktop app's sessions (the archive and Remote Control guards, `brain queue`, `brain sessions`) no
  longer parses the connectors' settings of each session file, nearly all of it. A file cut short is still reported as
  unread; damage inside those settings, or between them and the next key read, no longer is. The file of the session
  to archive is still parsed whole (docs/performance.md; `wi-brain-session-index-connector-configs`).
