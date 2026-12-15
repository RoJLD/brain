section: Fixes

- One `brain sync` now leaves nothing stale after a pin move: it renders the marketplace (and `AGENTS.md`) and writes
  the Project and Setting nodes before the links graph that reads them, so a new engine's hooks and settings are linked
  in that pass instead of the next one. The loop that repeats the derived views until they stand still also watches the
  store's other nodes and edges (a node the premises' step files or moves), no longer the docs alone. A render that is
  refused still fails the sync, after the views that do not need it (`wi-brain-sync-render-before-links`).
