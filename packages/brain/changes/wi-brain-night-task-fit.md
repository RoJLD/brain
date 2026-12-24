section: Fixes

- `brain tidy` keeps a worktree that the night queue names. Its lot has not run, so its branch has no commit of its own
  and read as merged: once the session that prepared it was archived, the worktree went. A queue that cannot be read
  keeps every worktree (`wi-brain-night-task-fit`).
- A night session starts with `gh pr merge` denied, in Bash and in PowerShell, whatever its permission mode: the night's
  own gate merges.
- The digest of a night that never ended says so in its first line (« NOT ENDED »), where it said « ran to its end ».
  It is now written before each turn and before a lot's PRs are gated, the lot in flight listed, so that a night killed
  outright leaves what it was doing and the PRs no gate saw.
