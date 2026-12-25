section: Fixes

- On Linux, a program that cleared its environment (`env -i`, a test runner that starts from an empty one) no longer
  outlives the night lot, the check or the test run that was stopped at its bound or interrupted: it is found below the
  program that started it, while that one runs. There, a stack that a lot brings up says that it outlives the lot, and
  stays with all it starts (on Windows, still only one declared `detach: true` whose program is no shell nor
  interpreter). A program whose environment cannot be read (another user's, or one that wrote its title over it) may be
  either: it is not stopped, and the night's digest names it, « left running, not stopped »
  (`wi-brain-night-bounds-review-lows`).
