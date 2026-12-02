section: Added

- Project lineage (`wi-brain-project-lineage`, spec-brain-project-ids ID-2): a registry entry's `lineage`, a list of
  events (`merged_into`, `split_into`, `split_from`, `became`, each with `at` and `adr`), says where a project went;
  `brain check --all` checks its shape, its targets (registry ids), its status and a merge chain; `--project` on a
  merged tombstone runs as the project it was merged into, with a notice, and a split, became-process or archived one
  is refused naming its fate; `brain projects` (and `--json`: `lineage`, `fate`) and `brain scopes` show it. A
  tombstone may keep its `repos:`, read for their names only, so a retired private project's repo names stay in the
  deny feeds. A store whose schema declares the type `Project` gets from `brain sync` a node per registry entry and
  scope container (`project-<id>`, `brain.projectnodes`) with `part_of`, `spans`, `merged_into`, `split_from`,
  `became` and `decided_by` edges; `brain check` says when they are stale. Readers note a single mapping and an
  unknown kind or key (strict, CI: errors); an older brain refuses `lineage` and `repos` on a tombstone.
