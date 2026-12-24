section: Fixes

- `brain tidy`, `brain refresh` and `brain close` remove a finished worktree whose ignored files a command can all
  rebuild: a virtual environment of any name (its `pyvenv.cfg` says it is one), `node_modules`, more tools' caches. An
  environment is searched first: a `.env`, a key, a database or a repository in it keeps the worktree and is named, where
  `.venv/.env` went without a word. A build folder (`build`, `dist`, `target`) still keeps it: hand-made files lie there
  (`wi-brain-worktree-rebuildable-ignored`).
