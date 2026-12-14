section: Added

- `brain tech measure [TECH|LIMIT] [--json] [--write] [--today D]`: each limit (an Assumption a technology reaches
  by `limited_by`) read from its `measured_by` when that names a measure of the premises' evaluator (`probe:NAME`,
  `ledger:cost.Nd`, `ledger:sessions.Nd`, `node:ID/PROP`, a bench's number); `--write` records `props.value`,
  `props.measured` (the day) and `props.measure_evidence`, once a day; a `measured_by` in free text is listed, never
  written (`brain.techtriggers`).
- `brain tech triggers [TECH] [--json] [--write] [--offline] [--today D]`: an alternative's `trigger` written as a v1
  check is read by the premises' evaluator, met when the check holds; its rows join the evaluator's triggers (type
  `alternative_to`), so `brain sync` files a met one as a revisit DDR (review the choice in force, trial the
  alternative, keep it; linked to the ADRs that chose it) and the alerts pass shows one not filed yet; never a change
  of a ring or an edge. A trigger without a metric is a dated review line in the weekly digest's premises section
  until its edge's `review_by` is later than the week. `brain tech add --trigger v1:...` checks the check before it
  writes; `brain tech why` shows a limit's last measure (`wi-brain-tech-triggers`).
