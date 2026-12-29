section: Fixes

- A `/clear` or a `/resume` no longer stops the session's background commands: Claude Code goes on, and so does a server
  it started (`wi-brain-reaper-session-end-reason`). At a real end, the reaper stops the processes it recorded even when
  `/proc` is slow, and the whole group gets the last signal, not only the processes it had listed
  (`wi-brain-reaper-survivors`).
