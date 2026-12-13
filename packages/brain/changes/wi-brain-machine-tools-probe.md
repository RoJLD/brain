section: Added

- `brain doctor` probes the machine's toolchain (`wi-brain-machine-tools-probe`): each tool's version (claude, node,
  pnpm, pwsh, Windows PowerShell, git, the PATH's python, gh), on a `toolchain` line and in `brain doctor --json` as
  `brain.toolchain` (`{tool: {found, version}}`, additive in `brain.status/v1`; null when not probed: `--quick`, a timeout or an error). The Claude CLI
  is found as `install.ps1` finds it: `config.json` `hosts.<name>.tools.claude` first and only where it points
  (`declared: true`), else the PATH, the desktop app's copy, its remote copy, with its `channel` (`path`, `desktop`,
  `desktop-remote`, or `file` for a declared path); a desktop copy's version is its folder's name, nothing started.
  The hand declaration stays the override; for a hub to record per machine.
