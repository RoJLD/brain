section: Added

- Node aliases (`research_graph.aliases`, `wi-brain-node-aliases`): a node's other names in `props.aliases`, a list of
  strings, on a node of any type. `check` refuses an alias that folds (case; runs of spaces, `-`, `_`, `.`) to its own
  id, another node's id or another alias of the store; `item`, `decisions`, `impact`, `milestone`, `code` and
  `provenance` read an alias as its node's id with a note on stderr; an edge that names an alias is still refused at
  load, its message giving the id to write. A prop, so every store reads as before, and an older engine reads a store
  that has it.
