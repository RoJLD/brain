section: Added

- **The branch health indicator** (`wi-brain-branch-health`): `brain health branches` (and `--all`), `brain
  branches [--project P | --all] [--json]` and an alert per repo in `brain alerts` and `brain status` (source
  `branch`, key `branches:<repo>`) name the branches NOT merged into the default branch whose last commit is
  config.json `branches.idle_days` (default 14) days old or more, with their last commit and PR, instead of the raw
  branch total; a branch whose tip is the head its merged PR had counts as merged (a squash leaves no ancestry).
