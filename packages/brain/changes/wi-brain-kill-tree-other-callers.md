section: Fixes

- The pull of the engine's clone (`brain refresh`, `brain release apply`), `brain projects clone`, `brain ship` and the
  targeted tests (`brain test --verdict`) stop a program at its timeout with everything it started, in one call, as the
  engine's other timeouts do since `wi-brain-kill-tree-job-object`: a job object on Windows, where `taskkill` could miss
  a process started during the kill. On Linux, a program that had left the child's process group is now stopped too
  (`wi-brain-kill-tree-other-callers`).
