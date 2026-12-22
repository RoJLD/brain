section: Changes

- The merge gate's wait for a CI check still running on a PR's head (`brain merge-ready`, `brain ship --run`)
  defaults to 2700 s instead of 600 s: the engine's Windows jobs take 20 to 35 min, and the first train refused an
  engine PR for that alone. `config.json` `merge.ci_wait_seconds` still sets it; a green or failed CI answers at
  once (`wi-brain-ship-ci-wait-engine`).
