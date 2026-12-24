section: Fixes

- A program the engine stops at its timeout leaves nothing running on Windows, when it is a format's check, a command
  probe, a night lot's session or the CBM code index server. `taskkill /T` ends one process after another, so a parent
  whose child just ended could start a new one that the kill never saw. Each of the four now starts suspended in a job
  object of its own and is ended with it in one call (`brain.proctree`); a machine that refuses the job keeps
  `taskkill`. On Linux and macOS the CBM server's children are now stopped with it too. `brain engine clone`,
  `brain ship` and the targeted tests still use `taskkill` (`wi-brain-kill-tree-job-object`).
