section: Fixes

- An alert about a task or a repo whose name holds a space no longer stops the alerts pass: its key kept the space, the
  history refused it, and the alerts of that pass, sent but not recorded, were sent again (about once an hour with the
  default throttle). A key now writes each run of spaces `-` and stops at 200 characters, in the state already on the
  machine too (`wi-brain-alert-key-spaces`).
