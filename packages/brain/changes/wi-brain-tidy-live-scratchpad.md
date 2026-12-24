section: Fixes

- `brain tidy --apply` no longer removes the temp folder of a live session that has no child process (a plain `claude`):
  at once when its start folder was gone, else after 48 idle hours. Claude Code's own record of its running processes
  names the session; a process without a record keeps every session folder of the folder it was started in. A session's
  folder or a lot's copy that holds a `.env`, a key, a database, a git worktree or a clone with work its remotes do not have stays too, named in
  the plan
  (`wi-brain-tidy-live-scratchpad`).
