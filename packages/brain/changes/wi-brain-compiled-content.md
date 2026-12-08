section: Added

- **The compiled content** (`wi-brain-compiled-content`, opt-in `config.json` `compiled.on`): a detached job at
  each session end (`brain rules compile` now) writes the snapshot of main's rules (`<BRAIN_HOME>/content/current`,
  fetched, never the working copy) and each level within its cap and the session's budget (`<BRAIN_HOME>/compiled`);
  the session start reads only those files, in bash builtins, offline the last state with one line saying so; one
  hook per level (global, machine, project-on-machine: `inject-level.sh`); over the budget the preferences are held
  out to an index, a lock or a guardrail never; a subagent gets the locks, the guardrails and the machine's facts.
  `brain rules explain` says what is injected and why (`--check` fails over the budget), and `brain status
  --machines` lists each machine's heartbeat, in counts only.
