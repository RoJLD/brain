section: Fixes

- `brain sync` links a decision record without `links` to the ADR, item, spec or milestone its `applied.in` names (what
  `brain record ddr --applied` writes) (`wi-brain-ddr-applied-in-edges`).
