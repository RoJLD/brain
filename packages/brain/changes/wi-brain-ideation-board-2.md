section: Added

- `brain idea add` files what comes before a work item or a project (an idea, a thesis, the first lines of anything), with the
  words as they were said and who said them, in the project's own store, or its host's for a hosted project. `--scope`
  files it for a project that keeps no store, never one of a stricter class; a public repository's store is refused
  (`wi-brain-ideation-board`, [`docs/ideas.md`](docs/ideas.md)).
- `brain idea promote`, `merge`, `defer` and `drop` decide on it, each with what it became or the reason. What waited on
  the idea then waits on what it became; putting it away or giving it up is refused while something open waits on it. A
  refused command writes nothing (`wi-brain-ideation-board`).
- `brain idea add --from ID...` turns work items into ideas in place, a plan first; `brain idea promote ID --back` gives
  the item back (`wi-brain-ideation-board`).
- `brain ideas` lists them by status (`--json`: the contract `ideas` v1). `brain sync` writes the page `ideas_graph.md`
  over the stores of the root, without those of the personal sphere or of a stricter class than the page, and `brain
  check` warns of an idea put away or given up with no reason, or promoted
  into nothing (`wi-brain-ideation-board`).
- An open idea with a question (`props.open`) is in the decision queue. An idea's status moved on two branches merges
  by its order, an idea is moved and split like an item (`brain item move`, `brain graph split`), and one that keeps a
  `wi-` id is no longer read as the item two pull requests build (`wi-brain-ideation-board`).
