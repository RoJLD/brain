section: Added

- `brain decision premise list --propose [NODE] [--live] [--json]` proposes, at zero token and without writing, the
  premise edges that a decision's prose already names by id (`wi-brain-premises-backfill`): a `revisit_when` for each
  node, wave or config Setting named in the « Revisit if » of an ADR in force, its `when` following the target
  (`done`, `wave-closed`, `changed`, else `judgement`), and a `rests_on` for each node named in a reason prop
  (`priority_reason`, `decided_*`, a milestone's `trigger`). Each proposal carries its state (`open`; `met`; `known`,
  closed by the ADR's own day; `judgement`), whether its source is live, the clause that names it and the `brain
  decision premise add` line that records it once reviewed; a `met` or `known` one has no line and says
  `files_at_once`, since the next sync would file it at once as a revisit DDR. Premises already recorded, and
  reason-prop targets the node is already `decided_by`, are left out and counted. `--live` is refused without
  `--propose`.
