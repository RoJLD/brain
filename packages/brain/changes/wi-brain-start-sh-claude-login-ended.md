section: Added

- `start.sh` asks for the Claude login again when it ended, as `brain launch` does: `claude auth status` exits 0 past
  the end too, so the end's date is read (`wi-brain-start-sh-claude-login-ended`).
