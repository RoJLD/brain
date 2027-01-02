section: Added

- `projects.yaml` takes `owned:`, a project's files nobody edits by hand, each generated, frozen or written by a command,
  with what to do instead (brain.ownedpaths, docs/guards.md, « Owned files »). `brain check` reads the list and warns
  when a frozen file has changed since its day; a file declared generated is a view for `brain views`, the gate and the
  commit guard. An edit is not refused yet (`wi-brain-guard-generated-files`).
