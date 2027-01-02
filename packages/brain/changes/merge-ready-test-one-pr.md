section: Added

- `brain merge-ready PR --test` tests one pull request on main as it is now: merged as GitHub merges it, with the tests
  `brain impact` chooses run there, so that two pull requests green alone do not break main together. `--test` needed
  `--with` before; `--python` still needs `--test` (`wi-brain-merge-queue-combined-ci`).
