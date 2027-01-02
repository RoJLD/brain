section: Fixes

- An item that depends on an Idea at `active` no longer starts while the idea is still being debated: `brain next`,
  `brain status`, the waves and their proposal, the resume pack, the agenda and the life review read a prerequisite's type with
  its status, in the store and across two (`brain.chain.met`). A prerequisite of any other type is read as before
  (`wi-brain-ideation-board`).
- `brain item link` refuses `overlaps`, an edge the triage of the ideas will generate, and an `overlaps` between two nodes no
  longer keeps them from being linked otherwise (`wi-brain-ideation-board`).
- A lesson that `led_to` an idea is read through what the idea became; an idea put away or given up no longer counts as its
  fix on the way, so the lesson's item is proposed when it recurs (`wi-brain-ideation-board`).
- A project created from the template `research` starts with the layer `ideas` at version 2
  (`wi-brain-ideation-board`).
