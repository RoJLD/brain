section: Fixes

- `brain wave close-merged` refuses a `--since` or `--until` that starts with `-`, which git would read as an option.
  The release forecast of `brain next` and `brain wave check` runs the preview script only in a
  repo with a remote that is `engine.repo`, as the personal brain's `config.json` names it; another that holds a script
  of that path gets one line. `brain wave retro` leaves no git
  object in the repos it reads (`wi-brain-cli-surface-declarations`).
