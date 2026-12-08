section: Added

- `installer/preflight.sh`, stage 0 of a launch (`wi-brain-launch-preflight`): a POSIX script that needs only a shell
  and changes nothing (it never runs sudo, never downloads, never writes a file, and never starts `pwsh` or `gh`,
  which write into the home). It lists what a bare Linux machine lacks with the command for each: one root line for
  the system packages (ICU for `pwsh` among them) and the lingering, PowerShell and `gh` in the user's home without
  sudo, each archive checked against a sha256 the script pins. It prints the owner's gestures in order (sudo, the
  GitHub login, the installer, git's identity, the seat, the alerts pass) and exits 0 when nothing required is
  missing. The CI's `preflight` job runs shellcheck, its tests under dash, and the script in bare Ubuntu and Fedora
  containers, Ubuntu taken to ready with nothing written into the home (`packages/brain/docs/launch.md`).
