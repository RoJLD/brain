section: Fixes

- The guard's backstop decides before `hooks.json`'s 30 s (`wi-brain-windows-ci-flakes`): `guard.sh` reads the
  locked floor and `guards.owner_strict` (a subshell and `awk` each) beside the Python, 8 s before the backstop, no
  longer after the kill, where those forks took the decision seconds past it on a loaded Windows machine (1.5-5.9 s
  measured), past the 30 s where Claude Code lets the call through unjudged. The decision waits for them until 29 s
  after guard.sh's start at most; not read by then, the floor counts as unknown and every call is refused. The guard's
  soft deadline counts on `time.perf_counter` instead of `time.time`, which moves by 15.6 ms steps on Windows before
  Python 3.13 and with the wall clock (a 2 s deadline was given up after 1.99991 s). `brain test --verdict` says a
  wait for a test slot only for the rounds that found none free, no longer the claim that took one (« 1 s waited for
  a test slot » on a green run with every slot free).
