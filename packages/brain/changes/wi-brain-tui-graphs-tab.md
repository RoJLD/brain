section: Added

- The cockpit's Graphs tab (`wi-brain-tui-graphs-tab`; its name and place by PREM-6, after Features, on the key `G`):
  every graph layer and external graph of the scope, as `brain graphs --json` lists them (`--all` when the scope is
  every project), read at each probe and after the project changes. One row per store layer, code index repo and
  backend, documentation graph, and store that cannot be read, with its state, nodes, edges, last commit and readers; a
  stale one in yellow, an error in red, a state the cockpit does not know shown as it is. Enter opens its counts, its
  freshness, the commands that write and regenerate it and every reader; `f` keeps the rows to look at. `brain tui
  --once --tab graphs` prints it (docs/graphs.md, « In the cockpit »). The tab's query line, `brain graphs search`
  (PREM-8), has its extension point and comes with `wi-brain-graphs-search`.
