section: Fixes

- The installer and the install guide on a first Linux machine (`wi-brain-install-linux-defects`): `install.ps1`
  finds the Claude Code CLI the desktop app keeps on a machine it reaches over SSH, `~/.claude/remote/ccd-cli/<version>`
  (the newest; the program itself or a folder holding `claude`), after the PATH and the app's own folder, where only
  `-Claude` found it; docs/install.md clones the engine whole into a folder named `brain`, runs the installer from the
  tag (`git switch --detach`), then puts the clone back on its default branch (a shallow clone of the tag left
  `brain status` with `no default branch`, in a folder no registry names; the release step moves the new lines); the CI
  tests the engine's floor to Python 3.14 (research-graph on 3.10 to 3.14, the brain command on Linux on 3.12 and
  3.14), where a Linux server's system Python already was.
