section: Fixes

- On Windows, `brain night` killed outright (the task's time limit, `Stop-ScheduledTask`) no longer leaves the running
  session and its tools behind: the system ends them with it, and a stack the lot brought up during that turn too. A turn
  that ends by itself still leaves a stack running (`wi-brain-night-tree-kill-windows`).
