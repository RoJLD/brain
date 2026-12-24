section: Fixes

- `brain tidy`, `brain refresh` and `brain close` remove a finished worktree whose ignored files a command can all
  rebuild: a virtual environment of any name (its `pyvenv.cfg` says it is one), `node_modules`, more tools' caches, any
  folder tagged as a cache (cargo's `target`), Python's `build` and `dist`. What a tool did not put there keeps the
  worktree and is named: a hand-made file in `build`, a `.env`, a key or a database in an environment, where
  `.venv/.env` went without a word
  (`wi-brain-worktree-rebuildable-ignored`).
