section: Added

- A node's own files (`wi-brain-graph-file-per-item`, docs/formats.md « A node's own files »): a WorkItem, Spec or
  Milestone may live in `nodes/<id>.yaml` and the curated edges it is the source of in `edges/<id>.yaml`, which every
  engine already reads. `brain graph split [--write] [--json]` moves a store's work nodes and their edges of
  `edges/work.yaml` there (a plan, then `--write`; the same nodes and edges after, else nothing written; a cut run
  resumed by running it again), and once a type has its own files `brain item add` and the other writers of the work
  files put that type's new nodes and their edges in theirs. Split a brain once its machines run this release: an older
  engine's YAML memo (1,024 files) reads a split store from disk on each pass.
