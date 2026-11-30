section: Fixes

- `brain check` and `brain permissions check` in a project brain with no `permissions.yaml` of its own (it falls back
  on the personal brain's) no longer refuse the rules naming the personal brain's projects: the projects a
  `permissions.yaml` names (a project or local rule, `tenants.*.projects`, `sessions.*.project`) are checked against the
  registry beside it, its own brain's, and a name unknown there is still an error
  (`wi-brain-permissions-project-brain`).
