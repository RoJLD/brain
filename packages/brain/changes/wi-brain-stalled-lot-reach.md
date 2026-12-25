section: Changes

- A child session that stopped for 3 hours or more with commits or files that are nowhere but in its folder is an alert
  at level `error`, sent once through the channels to which the brain's own project routes `error` (projects.yaml
  `notify: levels:`, the phone's for example; without a route nothing is sent); it was a `warn`, which a route for
  `error` and `critical` alone never sends. Stopped with its work pushed it stays a `warn`, and a child whose turn ended
  stays an `info`. A pass that cannot read the folder or the transcript keeps the alert as it was last known, so a slow
  disk neither closes it nor rings again. A child whose repo's path holds a space is no longer missed.
  `levels: {child: warn}` in the `alerts:` of the brain's own project, the only one that carries these alerts, puts
  every one of them at `warn`, a child whose turn ended included (`wi-brain-stalled-lot-reach`).
