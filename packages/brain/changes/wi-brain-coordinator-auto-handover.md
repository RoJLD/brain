section: Added

- A coordinator's hand-over is drafted for it: `brain handover draft` prints the note's body from what is on disk
  (the run mode and its hand-over threshold, the context now, the chain log and its last UPDATE lines, the live and
  stalled children with both ids, their PRs and what waits on the owner), with `TODO(coordinator)` sections to
  complete before `brain handover write --from FILE`. The master's watch says once, at the threshold (the run mode's
  `handover_at` when config.json sets one, else the owner's 60 % mandate), to draft it and to propose the successor
  as a card: the app starts a session only in a turn the owner typed. `brain handover check` lists the children and
  the predecessor's from the ledger where the app's files are on another machine (`remote: true`, exit 2 as before)
  (`wi-brain-coordinator-auto-handover`). A master already past a later step when this engine is installed gets
  no hand-over notice: the steps are said upward only.
