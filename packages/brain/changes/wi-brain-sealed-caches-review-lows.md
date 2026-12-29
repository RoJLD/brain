section: Fixes

- The YAML cache leaves out a worktree of a repo nested in the brain's own when a glob of `classes.stores` seals that repo;
  the floor of a bare repository holds its worktrees alone, no longer every project of the folder around it
  (`wi-brain-sealed-caches-review-lows`).
