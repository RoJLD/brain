section: Added

- `brain review stamp --pr N` in a GitHub repo also posts the stamp on the PR's head as the commit status
  `brain/review` (its counts only), and the merge gate (`brain merge-ready`, `brain ship --run`) reads it when it
  holds no stamp of its own for the head: a PR reviewed on one machine no longer blocks `review` on the merger of
  another. The gate trusts the latest status posted by a login of `config.json` `merge.review_signers` (default: the
  repo's owner); the CI checks, their wait and the train's proof leave the status out
  (`wi-brain-ship-stamps-across-machines`).
- `brain merge-ready` and `brain ship --run`'s gate run the public check themselves on a public repo's PR head when
  this machine holds no valid stamp of it (one made on another machine stays there): in a scratch worktree of the
  head, its commits beyond the base read as text whatever the PR's attributes say (a merge commit's own combined
  patch aside), gitleaks with the base's config, the PR's title and body; green, they stamp it here with the base
  they read against (a PR retargeted to a base that does not hold it is checked again), and a finding blocks with
  the first ones. An LFS file refuses,
  since the scratch reads its pointer only (an attribute file of the head or of a PR's commit whose bytes name
  `filter` and `lfs`, or `encoding`, under any name a checkout may read as `.gitattributes`, or a symbolic link of
  that name, or a pointer as git-lfs's decoder reads one; the files named by `git check-attr --source`, git 2.40,
  and the attribute file itself where git names none or may read it otherwise elsewhere): a file of the head is the
  owner's decision, a stamp made on the merger the message names with its content there (it reads the head's text
  files under 1 MB with their LFS content, and the PR's commits with the pointers only); an LFS object only in the
  PR's history is read by no check, so the PR's branch is rebuilt without it. `brain ship --run`'s sweep removes a
  gate's scratch no live check touched for 30 min. A head without a valid stamp on the merger no longer blocks
  `public` by itself (the owner's choice, 2026-12-22). The public check also scans a tracked symlink as its target's
  text instead of following it, and refuses a history git cannot read instead of reading it as empty
  (`wi-brain-ship-stamps-across-machines`).
