section: Changes

- The usage guard reads the personal brain wherever a session works: a `config.json` in the folder acted on, a project that
  is a brain of its own or a worktree, no longer moves it. Every key of `usage.guard` is concerned, not the caps alone
  (`enabled`, `memory`, `fresh_minutes`, `test_workers`, `wave_quota`, `allow_scope`...), as are `usage.master_budget` and
  the owner a refusal names. A brain named by `$BRAIN_PERSONAL` was read so already. A file `$BRAIN_CONFIG` names beside
  the personal brain's may lower `sessions`, `brainstorms`, `warn` and `critical`, and changes nothing else of them
  (`wi-brain-scope-inheritance`).
- A linked worktree takes the caps of its main checkout's project, wherever it is kept. A `config.json`, a registry, a tree
  or a cap that cannot be read keeps the last one read, with an error line that says since when, where a project's own caps
  were dropped before.
