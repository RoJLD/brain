section: Fixes

- `sync` keeps a decision's title whole in `_generated_decisions.yaml` (it was cut at 90 characters, often mid-sentence)
  and escapes a backslash in it: the next `sync --write` rewrites the long titles once
  (`wi-brain-graph-reads-small-gaps`).
