section: Added

- The graph adapters' contract (`wi-brain-graph-adapters`, `brain.graphadapters`, docs/tiers.md): one declaration
  per adapter in the tier registry, its third genre (`tiers.yaml` `adapters:`, a brain's `config.json`
  `knowledge.adapters` as a mapping), the shape `graph-adapter` v 1: direction (query, export, import, sync), exit
  (machine or a data-class exit), source, stable key, owned fields, narrow return, selection, class ceiling, format,
  command, state under `$BRAIN_HOME/adapters/<id>/`, and the tier keys. `brain check` refuses a declaration without a
  fallback or a class ceiling, a non-empty `owns` without sync or a narrow return, a ceiling above what its exit
  admits (brain.classes.POLICY), a built two-way sync and an unknown key. The JSON-LD export is declared as the first
  adapter, `jsonld`. `brain health ADAPTER` (`adapters`: every one) reports a declaration's requirements, its
  fallback and its state folder; exit 1 when a named one lacks a requirement. `config.json` `knowledge.adapters`
  still takes the list of names it took before.
