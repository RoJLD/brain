section: Fixes

- `brain brief` and the Milestones tab's Tree take a prerequisite as `brain next` does: read in the store of the
  registry that holds it, and an engine change met only once the release the brain pins holds it. The brief says under
  « Check » which prerequisites are still open, and which wait for a release, with their pull request; its subgraph
  describes a node another store holds instead of « not in this store ». An open item's row in the Tree says what it
  waits on (« after wi-x »); it is read again when the project's own files change. What could not be read is said, in
  the brief and in the Tree's heading. The cockpit's Frontier, `brain resume`, `brain collisions` and the generated
  `plan_graph.md` still read their own store alone (`wi-brain-prerequisites-read-alike`).
