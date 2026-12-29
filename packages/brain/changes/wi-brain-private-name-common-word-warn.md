section: Fixes

- `brain project add` and `brain check --all` warn when a project's name is a word of the engine or stands already in a
  public repo that is on this machine, with the count and the first places, before it refuses that repo's pushes
  (`wi-brain-private-name-common-word-warn`, `wi-brain-public-derive-public-repos`).
