section: Changes

- `brain check --all` refuses a setting written on a container of `scopes.yaml` (`never`, `budgets`, `notify`...), and one
  on a project's entry that nothing reads. They were accepted, or noted, and applied by no engine; `quiet`, `rules` and
  `members` are retired, each refusal naming the place to write instead (`wi-brain-scope-inheritance`).
