section: Fixes

- While an event file or a declared path of a project is missing, `brain alerts` no longer rings again an alert that a
  line of that file had closed, nor `unproven` or `silent` for a task whose runs are only there. What is new since still
  rings, and so does a task whose last run read is too old. A task's `missed` or `unproven` alert that a run read late
  disproves closes, though another declared path is missing for good (`wi-brain-alerts-missing-path-rings`).
