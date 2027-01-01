section: Fixes

- The secrets guard reads what `git merge`, `rebase`, `cherry-pick`, `revert` and `am --continue` record, as it reads a
  `git commit`; `--continue` cut short (`--con`, `--cont`) and `git am`'s `-r` and `--resolved` are read by the
  conflict-markers guard too. With no Python to judge them, a check that fails or does not finish in time, or a
  configuration that cannot be trusted, they are refused like a commit (docs/guards.md, « Secrets in a merge »).
