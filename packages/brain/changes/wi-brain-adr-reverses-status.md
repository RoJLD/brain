section: Fixes

- `brain adr new --reverses` is followed by the node: at the next `brain sync`, the decision it replaces is no longer
  `active` but `superseded` (`retired` in a store whose schema has only that word), the ones reversed before included
  (`wi-brain-adr-reverses-status`).
