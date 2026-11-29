section: Added

- **Delete at merge, and an archive before any remote branch deletion** (`wi-brain-repo-auto-delete-branches`):
  config.json `branches.delete_on_merge` (`{owner: bool, owner/name: bool}`) is the code host's
  `delete_branch_on_merge`, planned by `brain branches settings` (`gh api`, read only) and set by `--apply`, the
  owner's gesture (outside a Claude Code session only; in one, the `brain queue add`). `branches.archive` keeps each
  branch the engine deletes from origin (`brain tidy --remote --apply`, `brain branches archive --delete`): a ref
  `refs/archive/<YYYY-MM-DD>/<branch>` on origin in the atomic push that deletes it (the default), a git bundle in a
  store, or none, with a retention per class (`merged` 30 days, `unmerged` 365, `memory` 30, or `"forever"`) and per
  repo; `brain branches archived | prune [--apply] | restore BRANCH` list, prune (the owner's) and restore them.
