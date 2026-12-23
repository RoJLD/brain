section: Fixes

- In a linked worktree of a registered checkout, the other stores an edge names (`--foreign-store`, the foreign
  nodes, the ids `brain item link` accepts, `brain next`'s prerequisites, the decision impact) and the registry of
  modules another store keeps (config.json `modules.store`) are read in the worktree, at its commit, for the projects
  registered at that checkout or in a folder of it (`brain.projects.seen_from`), not from the main checkout's copies.
  A store the worktree lacks is still read in the main checkout when the main checkout holds it untracked (ignored,
  a repo of its own), under the label it has there (`lab:ext/graph`, never an absolute path of the machine); one the
  main checkout tracks is not at the worktree's commit and is not read. The one writer of the views runs in such a
  worktree at origin's tip: while the main checkout lagged (a registry found through `$BRAIN_PERSONAL` or
  `$BRAIN_PROJECTS`), a store whose edges name an id only the tip holds did not load there (« unknown target », its sync
  failed, `brain views --write --commit` committed nothing), and a store that loaded got its board's blockers and its
  module views from the main checkout's statuses and `modules.yaml`. The main checkout's copy of a store no longer
  counts as another store for that store itself, so an id deleted on the tip no longer resolves from it.
  `brain graph export` classes a worktree's file at its own place and as the same file of the main checkout
  (`classes.stores` globs and machine paths, a worktree beside the checkout or inside it), the strictest kept and an
  undeclared place counting as private, so a confidential store is refused from a worktree as it is from the main
  checkout; it also leaves out a personal-sphere id that the tip alone holds (`wi-brain-worktree-crossstore-read`).
