section: Fixes

- `brain wave close-merged` refuses a `--since` or `--until` that starts with `-`, which git would read as an option.
  The release forecast of `brain next` and `brain wave check` runs the preview script of the engine's own clone alone
  (a remote of the repo is `engine.repo`), never another project's file of that path. `brain wave retro` leaves no git
  object in the repos it reads (`wi-brain-cli-surface-declarations`).
