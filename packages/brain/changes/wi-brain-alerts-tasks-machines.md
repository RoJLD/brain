section: Fixes

- `brain alerts` leaves a task of `alerts: tasks:` to the machines its schedule names: one whose schedule of the same
  name has a `machines:` that names other machines rang `no run proven yet` once on every other machine, and stayed open
  there for good. The alert it had open there closes. A task whose runs on the other machine are read here is still
  watched. The machine named must run its own `brain alerts --notify` (docs/alerts.md); `brain schedule list` prints the
  machines of a schedule that is not for this one (`wi-brain-alerts-tasks-machines`).
