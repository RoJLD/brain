section: Changes

- `brain check --all` refuses a setting that nothing reads, in read mode too. On a container of `scopes.yaml`: the eight
  names it reserved (`rules`, `notify`, `quiet`, `capabilities`, `never`, `budgets`, `members`, `language`), and the new
  ones (`usage`, `automation`, `brief`...). On a project's entry: the same names but its own `usage`, `notify` and
  `audit`, which were a note. Remove them before updating: such a tree also stops `brain agenda --ics`, which writes
  nothing while the tree holds an error. `quiet`, `rules` and `members` are retired, each refusal naming the place to
  write instead (`wi-brain-scope-inheritance`).
