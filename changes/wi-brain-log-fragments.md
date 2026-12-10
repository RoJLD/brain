section: Added

- `research_graph.fragments` (`wi-brain-log-fragments`): a decision log's fragments, `notes/decisions/<id>.md` beside
  `notes/decisions.md` (a front matter with its `format`, then one dated heading), read by `sync` and `check` as logs of
  their own: a fragment's ADR or SDR stub takes the fragment's id and anchors at its file, and the coverage counts it
  there (`validate.decision_files`).
