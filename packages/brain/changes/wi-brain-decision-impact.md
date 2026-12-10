section: Added

- **The impact of a change on the decisions in force** (`wi-brain-decision-impact`, `brain.decisionimpact`): `brain
  decision impact NODE|ADR|SETTING|DDR [--as V] [--depth N] [--json]` and `brain decision impact --diff [BASE|A..B]`
  list the decision-bearing nodes a change puts at stake, grouped by effect (invalidates, weakens, enables, confirms,
  review), at zero token: one reverse traversal over the premises (`rests_on`, `revisit_when`), `decided_by`,
  `implemented_by`, `affects` and cross-store edges, two levels deep, a `holds` compared with the new value or status,
  a revisit trigger evaluated (`changed`, `done`, `above:N`, `after:DATE`...); a setting is named by its id or its key;
  a WorkItem reached carries its criticality index from the last saved forecast. `brain impact --diff` gains its entry
  adapters (code to CodeRefs, settings files to Settings, docs, the ADRs the decision log gains, `records/ddr`, the
  store's node files, locks to Packages) and a « decisions at stake » section (`changed_nodes` and `at_stake` in
  `--json`, added keys). `brain adr new --affects ID=EFFECT[:VIA]` records what a new ADR does, and with `--reverses`
  or `--decides` records the affects the walk finds (`--no-affects`: none). `brain decision ask --touches N=ID[,ID]`
  writes what each option would touch (an option's `touches`, an added key of the DDR) and prints its impact.
  docs/premises.md « The impact of a change », docs/impact.md « The decisions at stake », docs/formats.md.
