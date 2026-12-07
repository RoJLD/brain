section: Added

- One merger across machines, central mode (`wi-brain-ship-lock-repo`): config.json `merge.merger` names the machine
  that merges. On any other machine `brain ship PR` writes a ship request (the label `brain-ship` on the PR),
  `brain ship --run` refuses to start, `brain merge-ready` warns, and the guard refuses `gh pr merge` and `gh api`
  PUT on a pull request's `/merge` (`merges:merger`). The merger's `brain ship --run` queues the registry's ship
  requests first. Without the key nothing changes.
