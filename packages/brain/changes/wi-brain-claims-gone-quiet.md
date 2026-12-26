section: Fixes

- A claim already gone from the remote (released on its merge, or broken) is dropped without an error by the Stop hook's
  renewal and by `brain claim ITEM --release` (`wi-brain-claims-gone-quiet`).
- `brain night run --apply` ends with exit 0 when an empty queue alone keeps it from starting: no alert for an evening
  without a lot (`wi-brain-night-task-fit`). `brain lot check` no longer prints the command that removes a worktree the
  night's queue names (`wi-brain-lotcheck-queued-worktree`).
- `brain seat set` never prints back an account's id or an e-mail address typed by mistake, and refuses one given as a
  harness, a provider or a plan (`wi-brain-seat-set-echoes-id`).
