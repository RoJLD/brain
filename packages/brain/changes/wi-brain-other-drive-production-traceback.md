section: Fixes

- On Windows, a project whose production checkout is on another drive than its root no longer ends `brain next --all`
  and `--scope` in a traceback: its merged items are said not read, and every project is listed. The search of the
  engine's checkout in the registry takes that folder as declared and reads the other projects: it raised, the check of
  the engine's releases was then left out, and an unreleased engine change counted as met
  (`wi-brain-other-drive-production-traceback`).
