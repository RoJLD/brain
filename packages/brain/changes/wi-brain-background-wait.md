section: Added

- `brain sessions`, `tree` and `show` print `waiting` instead of `idle` for a session whose turn ended with a background
  task still running; `tree` and `show` also say what it waits for: the command, agent, workflow or monitor, since
  when, and how long the same kind took before in that session (a range when its runs differ much, nothing when it
  completed none). Read from the transcript at zero token
  (`wi-brain-background-wait`): the end of a task is its notification or a TaskStop, and a task the session's process
  took with it, by ending or starting again, or the machine did, is no longer awaited, nor a monitor past its own time
  limit. Of a command only the known programs it runs, their subcommands and script files are shown (`python -m pytest
  tests`), in the text as in `--json`: any other word may be a secret. `--json` keeps `state` idle and adds `background`. A
  server left running reads as a wait too: nothing in a transcript tells them apart. No overdue alert, and the cockpit's
  states do not change.
