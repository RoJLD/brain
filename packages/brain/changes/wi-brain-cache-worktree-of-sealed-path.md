section: Fixes

- A worktree of a repo that sits under a sealed machine path (`classes.stores`, `~/vault`) no longer has its YAML
  files written in clear in `<BRAIN_HOME>/cache/yaml` and `cache/index`: the path was read for the worktree's own
  folder only. A file of a worktree now takes the class of the same file in the main checkout, the stricter of the two,
  as `brain graph export` already did. With such a worktree, delete the folders `<BRAIN_HOME>/cache/yaml` and
  `<BRAIN_HOME>/cache/index` once after the upgrade (`wi-brain-cache-worktree-of-sealed-path`).
