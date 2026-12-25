section: Added

- `brain.forecast_joint`: the projects of a scope-tree node simulated together, in one run, where `brain forecast
  --all` runs each alone. One model of the projects' own (every item and milestone named `<project>:<id>`), one
  capacity for the scope, counted once, one scheduler order over every project, and an item that waits on another
  project's open item (`after_external`, an external gate) dated after it; the result is a forecast with, under
  `joint`, each project's range from the same futures and the links resolved. A module only: no command runs it
  yet, and no file or option of the command line changes (`wi-brain-forecast-joint`).
