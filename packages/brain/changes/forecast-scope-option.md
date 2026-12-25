section: Added

- `brain forecast --scope <node>` runs the joint forecast on a scope-tree node that holds several projects (`global`
  too): its projects simulated together, each project's range from the same futures and the links resolved in the
  text and under `joint` in `--json`, the result kept in `<BRAIN_HOME>/forecast/@scope/<node>/latest.json`. `--all`
  still runs each project alone (`wi-brain-forecast-joint`; docs/gates.md, « What reads them »).
