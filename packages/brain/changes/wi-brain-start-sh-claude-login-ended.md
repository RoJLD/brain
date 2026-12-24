section: Fixes

- `start.sh` asks for the Claude login again when it ended, as `brain launch` does: it trusted the exit code of
  `claude auth status`, 0 past the end too (`wi-brain-start-sh-claude-login-ended`).
