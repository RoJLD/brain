section: Fixes

- A project's old name resolves wherever a project is typed (`wi-brain-project-ids`, spec-brain-project-ids ID-1):
  `brain <alias> ...` runs that project's plugin and `brain docgraph pin <alias>` pins under its id, each with the
  notice `--project` prints; `$BRAIN_PROJECT` holding an alias keys the timing events by the id, silently (a hook's
  path). A name that is neither an id nor an alias behaves as before.
