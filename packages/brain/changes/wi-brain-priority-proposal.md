section: Added

- Priorities proposed, then validated (`wi-brain-priority-proposal`): `brain item add` without `--priority` proposes
  the new work item's priority at zero token (`brain.ranking.propose`: the value `brain next` ranks by, the wave it is
  placed in, the nearest stated deadline, the owner's words in its idea, its size; a validated priority of an open item
  waiting on it is inherited, a P0 only so) and writes `props.priority_proposed`, `priority_proposed_reason` and
  `priority_proposed_by: score`, never `props.priority`. `brain queue` and `brain next` end with the lane of the
  proposals not validated (`--json`: `proposals`); `brain item priority [ID... (--accept | --set P) | --all --accept |
  --recompute [--write] | --backfill] [--by WHO] [--json]` lists them, validates them by batches
  (`props.priority` and `props.priority_validated`, the proposal kept beside it), recomputes them, and reports what a
  backfill would propose without writing it. `brain sync` recomputes the score's proposals whose signals moved and
  never touches a validated priority; `brain forecast`'s keep rate counts the validation stamp; `brain next`'s rows
  and the plan view (`plan_graph.md`) show a proposed priority as `P2?`.
