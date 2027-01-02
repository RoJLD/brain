section: Added

- `brain serve` answers `/v1/structure?project=<id>`: a project in counts (its items by status, its milestones and how
  many are reached, the decisions that wait on the owner). It is the one path that answers a project of the personal
  sphere, which every other path still refuses: no title, text, id or file time of it is in the answer. A project
  missing here, whole or in part, is a 404 `not_here`, never a zero. Another project's `source_mtime` no longer moves
  with a personal project's store, and `/v1/items` lists the items of a project registered with `stores: []`, as
  `brain items` does
  (docs/serve.md; `wi-brain-api-personal-structure`).
