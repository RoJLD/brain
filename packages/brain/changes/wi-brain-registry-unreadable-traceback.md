section: Fixes

- A `projects.yaml` that does not parse no longer ends `brain` commands in a Python traceback: one line says the file,
  what is wrong and the line when YAML gives one, still exit 1, for a command that reads it, `--project` and a plugged
  project's commands included, wherever the file was found (`wi-brain-registry-unreadable-traceback`).
