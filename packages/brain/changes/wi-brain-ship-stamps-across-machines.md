section: Added

- `brain review stamp --pr N` in a GitHub repo also posts the stamp on the PR's head as the commit status
  `brain/review` (its counts only), and the merge gate (`brain merge-ready`, `brain ship --run`) reads it when it
  holds no stamp of its own for the head: a PR reviewed on one machine no longer blocks `review` on the merger of
  another. The gate trusts the latest status posted by a login of `config.json` `merge.review_signers` (default: the
  repo's owner); the CI checks, their wait and the train's proof leave the status out
  (`wi-brain-ship-stamps-across-machines`).
- `brain merge-ready` and `brain ship --run`'s gate run the public check themselves on a public repo's PR head when
  this machine holds no valid stamp of it (one made on another machine stays there): in a scratch worktree of the
  head, its commits beyond the base read as text whatever the PR's attributes say, gitleaks with the base's config,
  the PR's title and body; green, they stamp it here, and a finding blocks with the first ones. An LFS file (a
  `filter=lfs` path, or an LFS pointer in the PR's commits) refuses: the scratch reads its pointer only, so such a
  head is stamped by `brain check --public --history` on a machine that has its content. `brain ship --run`'s sweep
  removes a gate's scratch left over 30 min ago. A head without a valid stamp on the merger no longer blocks `public`
  by itself (the owner's choice, 2026-12-22). The public check also scans a tracked symlink as its target's text
  instead of following it, and refuses a history git cannot read instead of reading it as empty
  (`wi-brain-ship-stamps-across-machines`).
