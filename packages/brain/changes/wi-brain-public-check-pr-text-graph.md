section: Changes

- `brain check --public --history` and `brain merge-ready` read a pull request's title and body against the personal
  graph too: a private ADR's title or an id is refused there, also when the ADR is not merged yet or merged and not
  pulled here. A `Contract:` line may name its ADR by its id (`wi-brain-public-check-pr-text-graph`).
