section: Fixes

- `brain alerts` judges a task of `alerts: tasks:` on the machines its schedule runs on: one whose schedule of the same
  name has a `machines:` that names other machines rang `no run proven yet` on every other machine, at each pass. It is
  left out there, and the alert it had open closes (`wi-brain-alerts-tasks-machines`).
