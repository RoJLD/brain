section: Fixes

- While a declared path of a project is missing, or an event file cannot be read, `brain alerts` no longer rings again
  an alert that was sent, then closed on a line of that file, nor `unproven` or `silent` for a task no run of which was
  read: its proofs may be there. A file gone from a declared folder, or a declared folder that is empty, is not seen as
  missing. `unread` names what is left out, and a path that leaves a task out has an alert of its own,
  `events:unreadable:<path>`: `info`, then `warn` after a day, so that a path gone for good with its task is told. What
  is new since still rings, and so does a task whose last run read is too old. A task's `missed` or `unproven` alert
  that a run read late disproves closes, though another declared path is missing for good. An event whose text holds a
  line separator (U+2028) is no longer skipped (`wi-brain-alerts-missing-path-rings`).
