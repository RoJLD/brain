section: Fixes

- `brain tidy` keeps four things it could lose in layouts out of the ordinary: a worktree made in a bare clone under a
  name of git's own (`branches/x`, `modules/x`), a temp clone that a worktree elsewhere depends on, one with a file git
  is told not to look at (`skip-worktree`, `assume-unchanged`), and the record of a worktree renamed by hand, or whose
  disk is away while a file lies at its mount point; for a renamed one the plan gives the `git worktree repair` to run.
  A `~/.cache/brain-tmp` that is a link to another disk is swept as any other, a temp folder that is a mount says so,
  and what another pass removed at the same moment is said `gone`, no longer `failed`. `brain lot check` proposes to
  forget the lot's own missing worktree alone, never `git worktree prune`. The hook that looks at the disks waits two
  seconds for one that is away, so the budget's notice is no longer lost with it; a line that waits for the main thread
  no longer starts Python at each subagent's call, and is said at the main thread's next one; and one btrfs disk seen through two subvolumes is said once
  (`wi-brain-tidy-hourly-review-lows`).
