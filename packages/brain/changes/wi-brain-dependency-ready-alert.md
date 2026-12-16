section: Added

- The items that just became free to start: `brain next`, `brain next --all` and the alerts pass (source `ready`, level
  info, never with `--quick`) announce a startable item whose last prerequisite was met in the last 3 days, in a wave or
  in none (`brain.ready`, docs/next-all.md « Ready », `wi-brain-dependency-ready-alert`). `brain next --json` gains
  `ready` and `gate`.
- A prerequisite merged in the engine is met only once the release `config.json` pins holds it, for `brain next` and
  `brain wave plan` too: the row says « merged in brain #470, not in the pinned release ». An item of the engine itself
  stays free at the merge (`brain.releasedeps`). Read from git in the engine's clone; off without a pin, and said when
  there is no clone here or git fails. `brain wave plan --json` gains `unreleased` and `gate`.
