section: Fixes

- `research_graph layers add` and `layers upgrade` rehearse the planned schema with the `--foreign-store` stores given,
  as `check` loads the store: a store with an edge to another store's id could not take a layer or move one
  (`wi-brain-tech-graph`).
