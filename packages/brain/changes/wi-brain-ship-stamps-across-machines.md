section: Added

- `brain review stamp --pr N` in a GitHub repo also posts the stamp on the PR's head as the commit status
  `brain/review` (its counts only), and the merge gate (`brain merge-ready`, `brain ship --run`) reads it when it
  holds no stamp of its own for the head: a PR reviewed on one machine no longer blocks `review` on the merger of
  another. The gate trusts the latest status posted by a login of `config.json` `merge.review_signers` (default: the
  repo's owner); the CI checks, their wait and the train's proof leave the status out
  (`wi-brain-ship-stamps-across-machines`).
