section: Added

- `config.json` `merge.repos.<owner/name>.ci_wait_seconds` (0 to 7200): a repo's own wait for a CI check still
  running on a PR's head, read by `brain merge-ready` and `brain ship --run`'s gate for that repo's PRs alone, over
  `merge.ci_wait_seconds`; a blocked wait names the key it waited by (`wi-brain-ship-ci-wait-engine`). Set it only
  once every machine runs this release: an older engine's `brain check` refuses the unknown key against its schema.
