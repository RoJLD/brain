section: Added

- A claim is released on merge (`wi-brain-claims-release-on-merge`): once an item is closed on main, `brain close ID
  --pr "repo #N" --write` takes down its claim, and the merger (`brain ship --run`), after `gh pr merge` in the repo
  that holds a project's graph, the claims of the items the merge closed; any seat's, whatever its lease (a claim
  taken after the merge stays). `brain close --json` gains `claims`. With claims off nothing changes; claims on or
  off is each machine's, so set `coordination.claims` on every machine; a remote that cannot be read is said and
  stops neither the close nor the merge.
