section: Fixes

- `brain features search` reads what a feature's properties hold, no longer their names: `domain`, `repo`, `pr` or
  `merged` matched every feature, or every one a merged pull request had stamped, so that a question such as "which PR
  merged it" found them all. The index is rebuilt at the next read (`wi-brain-features-search-prop-keys`).
