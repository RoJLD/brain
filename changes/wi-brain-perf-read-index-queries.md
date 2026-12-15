section: Changes

- `show_item` and `LayeredGraph`'s `decisions`, `impact` and code lookup walk from the item instead of the whole
  graph: what an item relies on and what relies on it are reached along its own edges (the same sets as networkx's
  descendants and ancestors of the reliance graph, which is no longer built for them), and a node's texts are
  tokenised for the ids they name only when they hold the item's id. Same answers, a fraction of the time on a large
  store (`wi-brain-perf-budgets`).
