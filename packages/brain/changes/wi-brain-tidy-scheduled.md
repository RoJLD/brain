section: Added

- `brain tidy --all --apply` is ready to run each hour by itself: README.md (« The temp folders ») gives the registry's
  `schedules:` entry, `tidy-hourly`, which the owner arms with `brain schedule install --apply`. Each apply, by hand or
  by the task, appends what it removed, kept at its last look or failed to remove to `<BRAIN_HOME>/ledger/tidy.log`
  (three months kept). Just before each removal it looks again: a worktree whose HEAD moved or that a process entered,
  a temp folder written in since the plan, stay. One repo's error no longer stops the others. A worktree also stays with
  changes `git status` does not show (a file git is told not to look at, a rebase in progress), a commit no branch holds
  or submodules, and git no longer forgets one whose disk may only be unmounted (`wi-brain-tidy-scheduled`).
