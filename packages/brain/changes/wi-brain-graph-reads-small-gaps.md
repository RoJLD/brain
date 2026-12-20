section: Fixes

- A relative `--store` with `--project P` is read under P's root when P holds a store there: from another project's
  folder, that folder's store was read under P's name, class and floor (`wi-brain-graph-reads-small-gaps`).
