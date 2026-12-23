section: Added

- `brain sessions`, `tree` and `show` print `waiting` instead of `idle` for a session whose turn ended with a background
  task still running, and what it waits for: the command, agent, workflow or monitor, since when, and how long the same
  kind usually took in that session (no figure when it never completed one). Read from the transcript at zero token
  (`wi-brain-background-wait`): the end of a task is its notification or a TaskStop, and a task the session's process
  took with it, by ending or starting again, is no longer awaited. `--json` keeps `state` idle and adds `background`. A
  server left running reads as a wait too: nothing in a transcript tells them apart. No overdue alert, and the cockpit's
  states do not change.
