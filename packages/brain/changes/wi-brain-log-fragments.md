section: Added

- A log's fragments (`wi-brain-log-fragments`, docs/formats.md « A log's fragments », the contract `log-fragment` v1):
  once a journal's or a decision log's folder exists (`notes/journal/`, `notes/decisions/`), each new entry, and each
  line added to one, becomes a file of its own (`<id>.md`, a front matter with its `format`, `kind` and `at`), and the
  legacy file is no longer written. The writers that switch: the journal's `add`, the ADR log's `new`, the answers'
  `apply` and the close's journal line. Two lot PRs then never conflict on a log, on GitHub included. Every reader
  takes both forms in one order: the journal's `last`, the ADR log's `show`, `target` and `revisit`, `brain resume`,
  `brain digest`, `brain status`, the pins, the review's decision gate, the MCP server's decision index, an AR's ADRs,
  and research_graph's ADR coverage and stubs (a fragment's ADR node anchored at its own file, which an older engine
  also resolves). `brain check` reports a fragment the readers would misread (an error) or tolerate (an unknown key,
  kept; a newer format, read as text: a warning). Switch a brain on once its machines run this release: an older
  engine does not read the fragments.
