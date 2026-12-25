section: Changes

- The guard's soft deadline follows the machine, longer only and never past 27 s: per category, the larger of the
  configured one and the one the machine's own runs of the last 7 days ask for (measured once a day by `brain sync` and
  `brain refresh`), and 27 s at once when the guard's start alone took more than half of its deadline. What happens out
  of time does not change; the message says where the deadline came from and `brain perf --categories` lists the ones in
  force (`wi-brain-guard-deadline-follows-load`).
