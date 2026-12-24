section: Fixes

- `brain tidy`, `brain refresh` and `brain close` remove a finished worktree whose ignored files a command can all
  rebuild: a virtual environment of any name (its `pyvenv.cfg` says it is one), `node_modules`, more tools' caches, a
  build folder beside its manifest. Environments and build folders are now searched first: a `.env`, a database, a data
  file or a repository inside keeps the worktree and is named, where `.venv/.env` went without a word
  (`wi-brain-worktree-rebuildable-ignored`).
