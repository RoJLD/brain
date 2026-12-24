section: Fixes

- A blocking decision, action or permission about a rule or a note is no longer lost when its channel is down, nor kept
  for good by a quiet: its notification names no project, and no pass took it. The project that asked is now kept beside
  it on the machine, so the alerts pass sends it again, gives it up as any other message, and sums it up when the quiet
  ends, in a message of its own that still names no project. The sum-up of a quiet also leaves with a pass of one
  project whose channel another project declares, and a pass run with `$BRAIN_NOTIFY` `off` or `dry-run` no longer
  drops it (`wi-brain-pointer-message-never-sent`).
