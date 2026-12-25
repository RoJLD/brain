section: Fixes

- A night's session no longer merges through the engine, whatever the text of its call: the night sets
  `BRAIN_AGENT_SESSION=night` for each session it runs, and under it `brain ship PR`, `brain ship --run` and its trains,
  `brain views --pr` (but `--no-merge`, which the denied commands still stop when it is written after `--pr`),
  `brain decision answer` (an ID, `--batch`, `--captured`), `brain queue done` and an answer written by
  `brain record ddr`, or its `--import`, refuse. The rules that deny a session these commands read their text, and a
  variable, an alias, a script or an option in an unforeseen place got past them. While the night runs, a session that
  cleared the variable is still known on Linux and Windows, by the run above it. A stack that a lot brings up does not
  carry the variable. `git push`, `gh` and `curl` stay out of the engine's reach (`wi-brain-night-session-marker`).
- The denied commands of a night's session do not refuse `brain --project X journal add 'we ship the reader'
  --date 2026-12-24` for the words of its text, nor a command because its program lies in a folder named `brain`.
