section: Fixes

- `brain update` in a brain whose first commit is still to make moves `engine.pin` with the engine and leaves it to
  that commit; before, it spoke of a detached HEAD and left the pin at the old version
  (`wi-brain-update-no-first-commit`).
- After an update, the files that `brain sync` wrote and nothing committed are named (`wi-brain-update-names-synced-files`).
- The update's plan shows a long CHANGELOG in short (each version, what its upgrade asks, how many entries the rest
  holds) with the link to it whole, so the steps stay in sight; `--json` keeps it all
  (`wi-brain-update-plan-short`).
