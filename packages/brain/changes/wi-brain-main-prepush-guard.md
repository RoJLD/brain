section: Added

- `brain prepush install [--repo R]... [--apply]` (`wi-brain-main-prepush-guard`): a `pre-push` git hook, for every
  harness that runs git, refusing a push to `main` or `master` and a non-fast-forward push outside `refs/claims/`;
  the plan, `--apply` writes it (another tool's hook is never overwritten); `brain init` writes it in a brain that is
  already a git checkout. `brain check --history [--since DAY]`, without `--public`: the audit that every
  first-parent commit of the default branch came from a pull request (a merge « Merge pull request #N » or a squash
  naming its PR), exit 1 for any other.
