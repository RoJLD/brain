section: Added

- A merger per repo: config.json `merge.repos.<owner/name>.merger` names the machine that merges that repo, before
  the brain-wide `merge.merger`, so one machine can run the engine's merge train while another merges the brain's own
  repo. `brain ship PR`, `brain merge-ready` and the night judge by the PR's repo; `brain ship --run` starts on a
  machine some repo names, refuses a queued PR of a repo merged elsewhere and reads the ship requests of the repos it
  merges. The guard `merges:merger` still reads `merge.merger` alone (`wi-brain-merger-per-repo`).
