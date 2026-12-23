section: Fixes

- `brain wave plan`, `brain wave propose`, `brain next` and `brain next --all` no longer count a life item done once a
  pull request naming it merged: an item that takes the owner's clause stays open, and what depends on it still waits,
  as `brain wave close-merged` already left it. The plan lists it with the owner's command (« merged, left to its
  owner, open »; `--json`: `merged.owner`). When the typology catalog cannot be read, `brain next` goes on with the
  merged items counted open and says so (stderr; `--json`: the new key `errors`), and `brain wave plan` and `propose`
  stop with the reason. `brain next` says a bad entry in the project's `repos:` in `errors` too
  (`wi-brain-overlay-owner-items`).
