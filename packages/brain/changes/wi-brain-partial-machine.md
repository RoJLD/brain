section: Fixes

- A partial machine, with only some of the registry's projects (`brain.partial`, docs/partial-machine.md): `brain check`, `sync` and
  `refresh` say once which projects are not on this machine; `brain check` sets aside an edge to an id no store here
  holds and that bears an absent project's name (and no longer present project's name over it) as « not on this
  machine » instead of an error (a typo or an alias of the store's own node is still one), while `brain check --all`
  stays strict (`wi-brain-check-partial-machine`);
  `brain sync` no longer rewrites the graph's views (it wrote « Not derived » over the module map) of a store whose
  graph does not load because an edge names an id no store here holds, still writes the views that do not read the
  graph, and fails only when such an id is not an absent project's; a store that does not load for another reason (an
  edge to an alias of its own node among them) is synced as before (`wi-brain-sync-partial-machine`); the links graph keeps the previous links of a repo whose checkout
  is not here instead of dropping them, and says a repo whose main is behind origin's (pull it first); `brain projects
  --absent` and the installer's plan (its `clones` step) list the sibling clones a second machine lacks
  (`wi-brain-refresh-missing-repo`).
