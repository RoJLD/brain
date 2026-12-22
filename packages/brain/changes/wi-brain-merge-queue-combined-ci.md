section: Added

- **The door of a merge** (`merge.repos.<owner/name>.ready_required`, off by default;
  `wi-brain-merge-queue-combined-ci`): in a repo that asks for it, the guard `merges:ready` refuses a session's `gh pr
  merge`, `gh api` merge or graphql merge unless `brain merge-ready` is green for that very head and its merged tree was
  tested on the base as it is at that moment. `brain merge-ready PR --test` tests one PR's merge onto its base (before,
  `--test` went with `--with` only); a PR behind its base blocks there until it ran. `brain ship` and the night queue ask
  the same at their merge. While some repo asks, a merge in any repo is written plainly and names
  its repo (`gh pr merge N -R OWNER/NAME --merge`), or it is refused with that form: a merge in backticks or `$( )`
  inside a double-quoted string or an unquoted heredoc is one the shell runs, and so is refused; gh's own subcommand is
  written in clear. A call that names a merge in a text (a commit message, a body, a variable) runs only programs known to
  run nothing of it; with any other (`python`, `bash`) it is refused, and the way out is two calls. A write into git's
  own files beside it (`.git/hooks`, `.git/config`, a `.gitconfig`, a `.gitattributes`, a hooks folder; by a
  redirection, `cp`, `tee`, `sed -i`, `Set-Content`...) counts as such a program: a git command would run what they
  name. `guard.sh` refuses when no Python can judge.
  The merge-ready stamp is `v` 2 (the base's commit, the proofs of the merged tree); an older one counts as none. A head
  that blocks later, in `brain merge-ready` or in `brain ship`, loses its stamp.
- A set's proof (`brain merge-ready --with ... --test`) is the last PR's for the merge GitHub makes: it holds while the
  base has the files the others left and the PR leaves the base where it did in the set, so not for a PR stacked on one
  that was squashed or rebased since. The last PR's own change needs a test of its own, and all it chooses run. A set run again
  and now red loses its proof, a head seen red by `brain ship` or its train its stamp, and a head whose checks were all
  skipped or neutral is tested before it merges.
