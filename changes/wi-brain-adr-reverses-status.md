section: Fixes

- `sync` writes a decision that a later one supersedes (a `supersedes` edge to it) with the status `superseded`, or
  `retired` in a store whose schema has only that word for an ADR, instead of `active`; one with neither word keeps
  `active`. The next `sync --write` marks the old ones (`wi-brain-adr-reverses-status`).
