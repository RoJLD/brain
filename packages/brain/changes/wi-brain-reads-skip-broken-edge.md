section: Fixes

- `brain item show`, `brain items`, `brain adr show` and `brain serve` answer when an edge of the store names a node no
  store holds (a merge that lost it): the edge is left out, and the count and the first ones are said on stderr
  (`brain serve`'s log). Every read of the store failed before. `brain check` and `brain graph export` still refuse it
  (`wi-brain-reads-skip-broken-edge`).
