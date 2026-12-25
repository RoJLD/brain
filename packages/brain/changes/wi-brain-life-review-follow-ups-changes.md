section: Changes

- `brain check --all` reports what no reader sees in `config.json`, `projects.yaml` and `scopes.yaml`: a key written
  twice, an empty `classes:`, a class floor under another key (each a note, an error in strict mode), a scope tree that
  is named and missing (an error). A registered store that holds nodes and no `schema.yaml` is said unchecked where it
  was « no store, skipped » (a note, an error in strict mode) (`wi-brain-life-review-follow-ups`).
