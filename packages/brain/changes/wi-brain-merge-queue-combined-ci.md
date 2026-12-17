section: Added

- **The door of a merge** (`merge.repos.<owner/name>.ready_required`, off by default;
  `wi-brain-merge-queue-combined-ci`): in a repo that asks for it, the guard `merges:ready` refuses a session's `gh pr
  merge`, `gh api` merge or graphql merge unless `brain merge-ready` is green for that very head and its merged tree was
  tested on the base as it is at that moment. `brain merge-ready PR --test` tests one PR's merge onto its base (before,
  `--test` went with `--with` only); a PR behind its base blocks there until it ran. `brain ship` and the night queue ask
  the same at their merge. While some repo asks, a merge in any repo is written plainly and names
  its repo (`gh pr merge N -R OWNER/NAME --merge`), or it is refused with that form; and `guard.sh` refuses when no Python can judge.
  The merge-ready stamp is `v` 2 (the base's commit, the proofs of the merged tree); an older one counts as none. A head
  that blocks later loses its stamp.
