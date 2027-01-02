section: Added

- A usage cap written on a group of the scope tree holds for every project under it: `usage: {sessions, brainstorms, warn,
  critical}` on a container of `scopes.yaml` at `v: 2`, or on a project for what is under it. Each level only lowers the
  one above; a refusal names the group; `brain scope explain usage.sessions --scope P` says who set what. `brain check`
  refuses the setting until `engine.min` names an engine that reads it (`wi-brain-scope-inheritance`).
