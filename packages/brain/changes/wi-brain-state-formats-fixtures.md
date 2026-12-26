section: Added

- The engine's tests: each state file of `$BRAIN_HOME` that `brain migrate` covers (17) has a frozen fixture of every
  version it had, as a released engine wrote it (`installer/freeze_state.py`, run by v0.2.4 and v0.13.0), read, written
  over without a loss and held when its `v` is higher (`wi-brain-state-formats-fixtures`).
