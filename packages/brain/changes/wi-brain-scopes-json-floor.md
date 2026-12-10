section: Added

- `brain scopes --json` exports each node's class floor (`wi-brain-scopes-json-floor`): `floor`, its own
  `classes.floor` as declared, and `floor_effective` and `floor_from`, the strictest floor along its chain and the node
  that sets it (what `brain classes` resolves), each `null` without one; the document's `classes` lists the classes
  weakest first. A reader folds a confidential container from the export instead of a coarser rule. Additive keys:
  none of the old ones moves.
