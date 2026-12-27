section: Fixes

- `guard.sh`'s pre-filter starts the guards for a `git` read whose folder is the brain's home, however the folder is
  written; a `git` read in any other checkout still starts no Python. Update as soon as you can (`brain update`).
