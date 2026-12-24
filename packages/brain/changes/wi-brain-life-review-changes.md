section: Changes

- A goal put aside (a milestone of status `deferred`) is no longer on `brain today`, `brain agenda` and the Agenda tab,
  as a work item put aside is not (`wi-brain-life-review`).
- A store missing outside its project's root is named by its path in `brain today`, `brain agenda` and their `missing`
  key (`--json`), and in an agent's session by « a store outside the project's folder » (`wi-brain-life-review`).
- In an agent's session `brain today` and `brain agenda` no longer name the path of a personal project's store when they
  run in a linked worktree of a project that lists it, nor show the tasks of an unregistered folder inside a personal
  project's root, nor the items a personal project keeps in the store of the session's own (`backlog:`): they are
  counted (`tasks_left_out` in `--json`) (`wi-brain-life-review`).
