section: Added

- `brain wave retro WAVE [--repo NAME]... [--repo-dir D]... [--since DAY] [--until DAY] [--seen] [--all] [--json]`:
  a wave measured at its close, at zero token, from git and the graph (`brain.waveretro`, docs/wave-retro.md). Over
  the PRs merged in the wave's window (from the day the wave before it was reached to its own), the rounds of merging
  the default branch into each PR's branch and the files each resolved (those a plain replay of the merge leaves
  conflicted: `git merge-tree --write-tree`, each merge driver replaced by `git merge-file`), classed log, graph,
  generated, registry, doc or code, against the wave before; the hot files and the monolith candidates (a code file
  resolved in 4 PRs' rounds or more); the CHANGELOG rounds and the ADR renumbers; the predicted surfaces of the items
  the PRs deliver against the files they touched (precision, recall); the stale startable items (over 14 days) by
  priority; the DDRs answered over 7 days ago whose items are still todo. Each threshold crossed names the lessons
  that watch it (a lesson's `props.retro_check`); `--seen` marks them seen again, once per wave (`wi-brain-wave-retro`).
