section: Fixes

- The installer's first plan, made before the `brain` command exists, says what it cannot list yet: how many rules
  your `permissions.yaml` declares and where, and whether `-Apply` turns Claude Code's telemetry export on
  (`wi-brain-installer-first-plan-whole`).
- `install.ps1 -Apply` run in a Claude Code session goes on when only the schedules are refused there, and gives the
  line for your own terminal; `brain schedule install --apply` refuses nothing when it has nothing to change
  (`wi-brain-installer-schedule-refused-session`).
- `brain uninstall` finds the Claude CLI where the installer finds it, the desktop app's copy on a machine opened over
  SSH included, so the plugin and its marketplace go too; it names the folder the app leaves there
  (`wi-brain-uninstall-remote-claude`).
- The tag check that `preflight.sh` prints takes only an SSH signature by a key of your `allowed_signers`, of that very
  tag, as `start.sh` does (`wi-brain-preflight-verify-tag-kind`).
- `preflight.sh` says when the machine waits for a restart, and when `/tmp` is held in memory, with its size
  (`wi-brain-preflight-reboot-pending`).
- An install cut before its end (a closed terminal, a restart) is taken up by the next `install.ps1 -Apply`, which
  rebuilds the half-made Python environment it left; before, every later run failed on it
  (`wi-brain-installer-cut-venv`).
