section: Added

- The brain's loops as data: `loops.yaml` at a brain's root (`schemas/loops.schema.json`, `v: 1`) lists every loop
  with its scale (micro, meso, macro, era, stage), trigger or period, owner, budget, stop condition, what it may do
  (propose, or a gesture an ADR decided) and last run, plus the optional measured-loop fields (metric, evaluator,
  surface, keep, pattern, trial log). `brain loops` lists them, `--check` runs the rules, `--write` renders
  `notes/loops_graph.md` (`brain sync` too); `brain check` refuses a loop without a stop condition or a budget and
  names the stale view; a macro loop two periods past its last run is a warning and a `brain alerts` alert of source
  `loop`. No runner, and no loop writes the graph (docs/loops.md, `wi-brain-loops-view`).
