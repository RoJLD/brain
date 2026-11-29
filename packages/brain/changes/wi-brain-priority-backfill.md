section: Added

- `brain item priority --backfill --write` (`wi-brain-priority-proposal`, the owner's answer B): the score's proposal
  written beside each open priority it disagrees with that carries no validation stamp (`priority_proposed`, its
  reason, `priority_proposed_by: backfill`), `props.priority` never changed, an item carrying another module's proposal
  left; a backfill's proposal the score now agrees with is taken away. The lane of `brain queue`, `brain next` and
  `brain item priority` lists them as `P2->P3?`; `--accept` and `--set P` validate them (the stamp says the level
  replaced or kept), after which the item leaves the backfill. `brain sync` does not recompute them.
