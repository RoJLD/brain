section: Added

- A coordinator's successor can be the run of a scheduled task of the desktop app, which the owner creates once with a
  Manual schedule and the prompt `brain handover task-prompt` prints: `brain handover write --successor-task ID` offers
  the note to it, and `brain handover claim`, the run's first command, gives the newest offered note to one session
  only (exit 0 with the note and the next steps, 3 when none waits, 1 when the one `--note` names is another
  session's, 2 when the record cannot be read; `--list` says who took what). Who took which note is
  `<BRAIN_HOME>/handover/successions.json`, `v` 1 (`wi-brain-unattended-successor-start`). The engine creates and
  fires no task. Not checked yet: whether the app lets a session fire the task in a turn the owner did not type, and
  whether the run may start sessions of its own; the card stays the way when it does not.
