section: Changes

- The merge gate awaits a CI check still running on the PR's head instead of refusing `ci: running` at once
  (`wi-brain-gate-wait-running-ci`): `brain merge-ready`, its `--with`, and `brain ship --run`'s first gate of each PR
  read the head's checks again every `merge.ci_poll_seconds` (default 20) for `merge.ci_wait_seconds` at most
  (default 600), when no check failed and nothing else blocks. Past the wait the gate refuses naming the checks still
  running and the wait; a check that fails refuses at once; a head that changes during the wait refuses. `--no-wait`
  (both commands), or `merge.ci_wait_seconds: 0`, keeps the old refusal. Two new optional keys of `config.json`'s
  `merge` (an older engine ignores them).
