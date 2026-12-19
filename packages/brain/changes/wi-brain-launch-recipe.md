section: Added

- `brain launch`, stage 2 of a launch (`brain.launch`, docs/launch.md, `wi-brain-launch-recipe`): it settles the
  machine it runs on from its recipe, step by step, each read from the machine. The plan changes nothing: your gestures
  in order with their exact commands (the lingering session, the GitHub login or limited token, the engine and its
  plugin, git's identity, the seat, the notification topic), each skipped once done; then what the brain does (the
  profile, the clones, the schedules, the projects' own install commands) and the checks (the rules a session starts
  with, `brain doctor`). `--apply` is yours, in your own terminal (refused in an agent's session, a floor gesture of the
  automation catalogue): it does the brain's steps, then reads everything again. A cut run is resumed by the next one, a
  second run changes nothing. `--json` is a `lifecycle.report/v1` document; `brain queue`, on that machine, lists the
  gestures the last apply left. The GitHub token is typed into `gh`, and the command does not read, store or print
  it; a credential written in the registry's `origin` URL is still copied into each clone's, as `brain projects clone`
  does (docs/launch.md says how to take it out first).
- The recipe, in `config.json` `hosts.<machine>` beside `repos_root`: `profile`, `projects`, `harnesses`, `schedules`,
  `github`, `item` and `install` (a project's own command, its plan and what it prints once done), each optional, checked
  by `brain config --check`. `projects` narrows `brain projects clone` to what the machine holds; `schedules: false` takes
  a machine out of the registry's schedules; `profile` stands in for `tier` there. An engine before this version refuses
  these keys in CI (a note elsewhere): write them once every machine and your brain's CI run it.
