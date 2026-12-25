section: Added

- `brain tidy --all --apply` is ready to run each hour by itself: README.md (« The temp folders ») gives the registry's
  `schedules:` entry, `tidy-hourly`, which the owner arms with `brain schedule install --apply`. Each apply, by hand or
  by the task, writes what it removed, kept at its last look or failed to remove in `<BRAIN_HOME>/ledger/tidy.log` as it
  happens (three months kept). Just before each removal it looks again: a worktree whose HEAD moved or that a process
  entered, a temp folder written in since the plan, stay. Without `/proc` (Windows, macOS) only a Claude Code session
  started in the worktree is seen, and no temp folder is removed. One repo's error no longer stops the others: a
  `failed` line, exit 1. A worktree also stays with changes `git status` does not show (a file git is told not to look
  at, a rebase in progress), a commit no branch holds or submodules, and git no longer forgets one whose disk may only
  be unmounted. A session's temp folder now waits its 48 idle hours even once its worktree is gone: a pass took the
  evening's notes with the worktree. `brain close --write` alone still takes those of the PR's own worktrees at once
  (`wi-brain-tidy-scheduled`).
