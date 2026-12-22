section: Added

- **The door of a merge** (`merge.repos.<owner/name>.ready_required`, off by default;
  `wi-brain-merge-queue-combined-ci`): a pull request of a repo that asks for it merges only through the merge train or
  the merger (`brain ship`), with a green `brain merge-ready` of that very head whose merged tree was tested on the base
  as it is at that moment; `brain ship` and the night queue ask it at their merge. The guard `merges:ready` refuses a
  session's `gh pr merge`, `gh api` merge or graphql merge of that repo, whatever its stamp, and names `brain ship <pr>`;
  it asks GitHub nothing. `brain merge-ready` says `READY: brain ship N` there. `brain merge-ready PR --test` tests one
  PR's merge onto its base (before, `--test` went with `--with` only); a PR behind its base blocks there until it ran.
  While some repo asks, a merge in any other repo is written plainly and names its repo (`gh pr merge N -R OWNER/NAME
  --merge`), or it is refused with that form, and a call whose text names a merge outside its plain merges (a commit
  message, a body, a search, a heredoc, gh's help of a merge) is refused whatever may run that text: the way out
  is the text in a file, written by the Write tool. `guard.sh` refuses when no Python can judge. A ruleset on GitHub's
  side that lets only the merger's own identity update the default branch is proposed in docs/merge-driver.md, not
  applied: the owner chose it (2026-12-22) as the end of what the guard does not cover.
  The merge-ready stamp is `v` 2 (the base's commit, the proofs of the merged tree); an older one counts as none. A head
  that blocks later, in `brain merge-ready` or in `brain ship`, loses its stamp.
- A set's proof (`brain merge-ready --with ... --test`) is the last PR's for the merge GitHub makes: it holds while the
  base has the files the others left and the PR leaves the base where it did in the set, so not for a PR stacked on one
  that was squashed or rebased since. The last PR's own change needs a test of its own, and all it chooses run. A set run again
  and now red loses its proof, a head seen red by `brain ship` or its train its stamp, and a head whose checks were all
  skipped or neutral is tested before it merges.
