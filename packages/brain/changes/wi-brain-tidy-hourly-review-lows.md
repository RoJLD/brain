section: Fixes

- `brain tidy` keeps four things it could lose in layouts out of the ordinary: a worktree made in a bare clone under a
  name of git's own (`branches/x`, `modules/x`), a temp clone that a worktree elsewhere depends on, one with a file git
  is told not to look at (`skip-worktree`, `assume-unchanged`), and the record of a worktree renamed by hand, or whose
  disk is away while a file lies at its mount point; for a renamed one the plan gives the `git worktree repair` to run.
  A `~/.cache/brain-tmp` that is a link to another disk is swept as any other, a temp folder that is a mount says so,
  and what another pass removed at the same moment is said `gone`, no longer `failed`
  (`wi-brain-tidy-hourly-review-lows`).
