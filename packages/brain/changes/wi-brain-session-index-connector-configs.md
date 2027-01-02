section: Changes

- The archive and Remote Control guards, `brain queue` and the other readers of the desktop app's session files no
  longer parse the connectors' settings, nearly all of each file: they are cut out first, and what is left must still
  parse, else the whole file is read as before (docs/performance.md; `wi-brain-session-index-connector-configs`).
