section: Added

- The decisions layer v2 (`wi-brain-decision-premises`): the `Assumption` node type (statuses `unknown`, `holds`,
  `weakened`, `broken`; `statement` and `class` required) and the `rests_on`, `revisit_when` and `affects` edge
  types, additive over v1. `research_graph.premises` holds the v1 vocabularies (`kind`, `when`, `effect`, `class`,
  the `v1:` checks) and the loader's rule: every premise edge is kept in the graph's `premises` table and enters
  the DiGraph only when its node pair is free, so a premise never replaces another edge; a premise whose end the
  store lacks is set aside and refused by `check` by name instead of failing the load. `research_graph check`
  adds the premises' errors (a dangling premise, a checkable Assumption without a check, an `affects` from a node
  that is not an ADR, a premise written twice) and advisories (a value of a later vocabulary, kept and shown as
  `other`; a check of a later version, read `unknown`). `research_graph layers upgrade NAMES [--write]` moves a
  store's layer to the catalogue's version by a plan (what the newer version adds, appended; nothing removed).
  `research_graph init` writes v2.
