section: Changes

- `brain merge-ready` and `brain ship --run`'s gate run the public check themselves on a public repo's PR head when
  this machine holds no valid stamp of it (one made on another machine stays there): in a scratch worktree of the
  head, its commits beyond the base, the PR's title and body; green, they stamp it here, and a finding blocks with
  its counts. A PR checked on one machine no longer blocks `public` on the merger
  (`wi-brain-ship-stamps-across-machines`).
