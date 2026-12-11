section: Fixes

- On a machine the Claude desktop app reaches over SSH, `install.ps1` and `preflight.sh` now find the app's own CLI
  under its real names, `~/.claude/remote/ccd-cli/<version>-<build id>` (`2.1.345-0cb6427fc088`, the program itself),
  where `install.ps1` stopped at « Claude Code CLI not found » and `preflight.sh` reported `claude` missing
  (`wi-brain-installer-claude-cli-desktop`): both took only a bare `<version>`, and `preflight.sh` only a folder
  holding `claude`. The newest version by number wins, the newer
  file between two builds of one version; a name that is no version, an empty folder and a file this user cannot run
  are skipped. The installer's `cli` line names the path it took.
