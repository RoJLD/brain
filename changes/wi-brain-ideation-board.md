section: Added

- The layer `ideas` is at version 2: the status `promoted`, the edges `promoted_to` (an idea to the item, spec, experiment
  or idea it became), `overlaps` (generated, with a `score`) and `led_to` (a lesson to the idea of its fix). A store at version 1
  takes it with `research_graph layers upgrade ideas --write` (`wi-brain-ideation-board`).
- A layer file may say when a status joined (`status_since: {Idea: {promoted: 2}}`), and `layers upgrade` now delivers it: it
  adds the statuses that joined after the version the store holds, and only those, so a status left out of a
  store that records its layers' versions stays out. The comments of the schema stay where they are. A store with no `templates:` is no longer told « up to date » while such a status is missing
  (`wi-brain-ideation-board`).
- An `overlaps` edge never takes the place of another edge of the same two nodes, whatever the order of the files: the
  graph holds the other one, and every `overlaps` is listed in `graph.graph["beside"]`, where `check` verifies its ends and its `score` too (`wi-brain-ideation-board`).
- An item that depends on an Idea at `active` no longer counts as ready to start: the idea is still being debated.
  `check` names an open item left waiting on an idea already promoted, folded or dropped, with what to link it to
  (`research_graph.model.met`, `wi-brain-ideation-board`).
