section: Added

- A log's fragments (`wi-brain-log-fragments`, docs/formats.md « A log's fragments », the contract `log-fragment` v1):
  once a journal's or a decision log's folder exists (`notes/journal/`, `notes/decisions/`), `brain journal add`, `brain
  adr new`, `brain decision apply` and `brain close` write each entry, and each addition to one, as a file of its own
  (`<id>.md`, a front matter with its `format`, `kind` and `at`) and never touch the legacy file again, so two lot PRs
  never conflict on the log, on GitHub included. Every reader reads both forms in one order: `brain journal last`,
  `brain adr show`, `target` and `revisit`, `brain resume`, `brain digest`, `brain status`, the pins, the review's
  decision gate, the MCP server's decision index, the ADRs of an AR, and research_graph's ADR coverage and stubs (a
  fragment's ADR node anchored at its own file, which an older engine also resolves). `brain check` reports a
  fragment the readers would misread (an error) or tolerate (an unknown key, kept; a newer format, read as text: a
  warning). Turn it on in a brain once its machines run this release: an older engine does not read the fragments.
