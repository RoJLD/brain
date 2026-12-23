section: Fixes

- `brain brief` and the cockpit's plan views (the Milestones tab's Tree) take a prerequisite as `brain next` does: read
  in the store of the registry that holds it, and an engine change met only once the release the brain pins holds it.
  The brief says under « Check » which prerequisites are still open, and which wait for a release with their pull
  request; its subgraph describes a node another store holds instead of « not in this store ». An open item's row in
  the Tree says what it waits on (« after wi-x »). When the releases cannot be checked, both say so, as `brain next`
  does. The generated `plan_graph.md` still reads its own store alone (`wi-brain-prerequisites-read-alike`).
