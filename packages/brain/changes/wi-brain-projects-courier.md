section: Added

- `brain msg` reads the messages Claude projects in the cloud leave on a branch of the planning repo's remote (`config.json`
  `coordination.courier`, off until declared): `inbox`, `list`, `read`, `thread` and the owner's queue show them marked
  « not signed », screened like any other; they take no signed message's id, move no state and never reach the
  SessionStart notice ([docs/messages.md](docs/messages.md#the-courier); `wi-brain-projects-courier`).
- `brain msg send --to project:NAME` and `brain msg reply` to a project's message leave a file on that branch, in clear and
  not signed; `brain msg projects` lists the projects known (`wi-brain-projects-courier`).
