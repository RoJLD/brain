section: Fixes

- The secrets guard reads what `git merge`, `rebase`, `cherry-pick`, `revert` and `am --continue` record, as it reads a
  `git commit`; the short forms git accepts (`--cont`, `git am -r`) are read by the conflict-markers guard too. With no
  Python to judge them, or a configuration that cannot be trusted, they are refused like a commit (docs/guards.md,
  « Secrets in a merge »).
