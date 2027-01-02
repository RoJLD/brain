section: Fixes

- A `projects.yaml` that does not parse no longer ends `brain` commands in a Python traceback: one line says the file,
  the line and what is wrong, exit 2, for every command that reads it, `brain --help` and `--project` included
  (`wi-brain-registry-unreadable-traceback`).
