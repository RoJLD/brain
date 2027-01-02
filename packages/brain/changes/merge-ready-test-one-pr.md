section: Added

- `brain merge-ready PR --test` tests one pull request on main as it is now: merged as GitHub merges it, with the merge
  train's own tests (`brain test --changed --strict`) run there, so that two pull requests green alone do not
  break main together. `--test` needed `--with` before; `--python` still needs `--test` (`wi-brain-merge-queue-combined-ci`).
