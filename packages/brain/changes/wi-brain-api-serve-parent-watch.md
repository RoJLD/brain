section: Fixes

- `brain serve --parent-pid` exits with its parent even when that parent read its stderr through a pipe and took it
  along (`wi-brain-api-serve-parent-watch`): the parent watch wrote its « parent exited » line before shutting down,
  the write to the dead pipe raised, the watch's thread ended and the server ran on as an orphan, holding its port and
  the loaded graph. It shuts down first now, and its last line can no longer stop it.
