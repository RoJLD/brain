section: Added

- The guard's soft deadline per category (`wi-brain-guard-soft-deadline`, the owner's option A of 2026-11-29):
  Claude Code kills a guard at its 30 s `hooks.json` timeout and the call goes through unchecked, which 44 commits and
  pushes did in 2026-11. The guard now judges in a worker thread and waits no longer than the call's deadline, counted
  from guard.sh's first line: `config.json guards.deadlines` by category, else shell 17 s, edit 5 s, tool 6 s,
  `shell:commit` and `shell:push` 25 s (within 5-27 s). Out of time, a commit or a push is refused (out of time,
  retry), and so is a session's Remote Control or permission mode; `archive_session` asks the owner's card; every
  other call goes through, as a harness kill lets it, except while the locked floor is on or unreadable, when every
  call is refused (the locked copy's own 18 s timer would refuse it). A refusal the guard found before the deadline
  stands. `guards.deadline_fail` may tighten a category (open, ask,
  closed), never loosen one. The run goes to the guards ledger (guard `deadline`) and its exec event gets the step
  `out-of-time`. guard.sh stops a Python still running at `BRAIN_GUARD_KILL_S` (28 s: its start and imports, which the
  thread cannot bound) and decides the same way, recorded as the category `out-of-time`. `hooks.json` is unchanged.
  `brain perf --categories --propose` bounds its proposal at 27 s, the guard's ceiling. Cost: within the noise for an
  edit or a shell call (~1 ms in process, ~15 ms for guard.sh's process substitution on Windows).
