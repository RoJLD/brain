section: Added

- `brain project add NAME --tracked [--repo DIR]...` registers a project whose backlog, journal and decisions live
  in the brain that registers it, while its code lives in a repo of its own: `--apply` writes `projects/NAME/` there
  (a new graph store, `decisions.md`, `journal.md`, never over a file), then the entry (`root: .`, its store,
  journal and decision log, each `--repo` under `repos`). The code repo holds none of them, so it can be opened
  without a second copy (`wi-brain-tracking-in-brain`).
