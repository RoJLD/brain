section: Added

- `brain agenda --review` prints the owner's weekly review at zero token, writing nothing: the notes that wait in the
  notes home's `inbox/`, the tasks overdue, the goals (the owner's open milestones) none of whose items can move, the
  tasks that have waited on the same person or event for more than seven days, read from the store's git history, and,
  in the first seven days of a month, the tasks put aside (status `deferred`). It takes `--project`, `--scope`, `--all`
  and `--json`. An agent's session reads no task of the personal sphere but its own project's, and the inbox only from
  a project of that sphere (`wi-brain-life-review`).
