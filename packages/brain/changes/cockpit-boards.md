section: Added

- New views in the cockpit, each read only while it is shown (docs/cockpit-boards.md): the sessions' families with the
  workflows they launched, the queue and the frontier as trees of what waits, the lessons and what came of them, the
  projects with their links and a portfolio by stage, the items of a milestone as a network, the tests and the features
  without one, the permission rules in force and the requests, and the machine's day. Each one prints with
  `brain tui --once --tab T --view V`, and with `--json` (`wi-brain-tui-family-view`, `wi-brain-tui-workflows`,
  `wi-brain-tui-lessons`, `wi-brain-tui-permissions`, `wi-brain-tui-tests-view`, `wi-brain-perf-cockpit-tab`,
  `wi-brain-tui-projects-tab`, `wi-brain-tui-tree-views`, `wi-brain-tui-pert-view`).
- `brain forecast --what-if "wi-x=P0, capacity*1.5"` says how many days sooner or later each milestone would come, over
  the same simulated futures with and without the change, and writes nothing. `w` opens the same in the cockpit, where a
  set of changes can be kept under a name (`--scenario NAME`) (`wi-brain-tui-trajectories`).
- `brain milestone pert [ID] [--dot]`, `brain queue --tree` and `brain tests [--untested]` print the same data in text.
- A session whose turn ended while a background task of its own still runs is shown `waiting`, no longer `idle`
  (`wi-brain-tui-states-rest`).
