section: Fixes

- `brain views --write` (so `brain views --pr`) no longer refuses its own commit with « `_generated_links.yaml` and
  `notes/docs_graph.md` are stale on main »: `brain sync` wrote the links graph from the docs, then rewrote docs it
  reads (`docs/reference/`, the README), so one pass was no fixed point. Sync now writes the docs view after every doc
  of its pass and, when the pass changed a doc the links graph reads, writes the links graph again and, while it
  moves, the views derived from it, three passes at most, and says their count (« derived views: a fixed point in N
  pass(es) »); a pass that changed no such doc derives the links graph once, and a second run changes nothing
  (`wi-brain-views-pr-refuses-stale-main`).
