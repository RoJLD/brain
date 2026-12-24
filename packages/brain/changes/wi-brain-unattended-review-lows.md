section: Fixes

- The night's digest no longer says that a pull request was never gated when the night was stopped in the middle of its gate:
  it says that the gate had started, and to look whether it merged (`wi-brain-unattended-review-lows`).
- A stalled child whose folder cannot be entered is said (« cannot be entered: permission denied »), where it read as a
  folder with no work left.
- Without the desktop app, the usage governor no longer counts a night's session both among the sessions running and beside
  them.
- The README names the night's stops for a usage limit and an ended login, the lock of its queue, the level of a stalled
  child whose work is only in its folder, the `green-pr` alert and `brain queue add --blocking`.
