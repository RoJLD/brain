section: Added

- The task fields (`wi-brain-task-fields`): `due`, `scheduled`, `start`, `every`, `area`, `context` and
  `waiting_for`, optional props of a WorkItem or a Milestone, checked by `brain check` on a task (an item whose
  kinds take the owner's clause of done, or that recurs; a value outside the grammar a note in read mode, an error
  in strict mode). `brain task add | done | defer`, the
  owner's short form, refused in an agent's session: `done` closes with the owner's evidence and writes a
  recurring task's next occurrence as a new item (`recurs_from`). `docs/formats.md` (« Task fields ») maps them
  to Obsidian Tasks and RFC 5545 VTODO.
