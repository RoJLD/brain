section: Added

- A test-worker pool for the machine: the suites running at once take their `-n` workers from one pool
  (config.json `usage.guard.test_workers`, optional, default the logical processors, 0 for no pool) under
  `<BRAIN_HOME>/locks/tests/`. `brain test` waits when the pool is full, or starts with half of what it asked or
  more (its `-n` lowered), and says who holds each slot (session, pid, start); `--slot-wait S` ends the wait (exit
  124), and with `--verdict` the wait counts in the deadline. `brain test --slots [--json]` lists the holders. A
  holder whose pid is gone is reclaimed. `brain gate` and `brain ship` take their workers through `brain test`, and
  `brain ship`'s full suite takes one (`wi-brain-test-semaphore`).
