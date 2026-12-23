section: Fixes

- `brain wave plan`, `brain wave propose`, `brain next` and `brain next --all` no longer count a life item done once a
  pull request naming it merged: an item that takes the owner's clause stays open, and what depends on it still waits,
  as `brain wave close-merged` already left it. The plan lists it with the owner's command (« merged, left to its
  owner, open »; `--json`: `merged.owner`) (`wi-brain-overlay-owner-items`).
