section: Fixes

- One project's `stacks:` that cannot be read no longer hides the stacks of every other project from `brain alerts`,
  `brain status` and the cockpit: the others are read, the code index too when a stack that was read declares `index:`,
  and the project with the mistake has an alert of its own, `stacks:unreadable`, that says why. A stack name that two
  projects declare does so for both. The commands that start or check a stack still refuse the whole registry
  (`wi-brain-alerts-one-bad-stacks-file`).
