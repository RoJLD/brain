section: Changes

- The usage caps are the personal brain's wherever a session works: a `config.json` in the folder acted on, a project that
  is a brain of its own or a worktree, no longer moves them; a file `$BRAIN_CONFIG` names may lower them, never raise them.
  A linked worktree kept outside its project takes the project's caps. A registry or a tree that cannot be read keeps the
  last caps read, where a project's own were dropped before (`wi-brain-scope-inheritance`).
