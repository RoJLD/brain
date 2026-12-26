section: Fixes

- `brain uninstall` names the engine's clone the install guide makes (`~/brain`), which it leaves on the disk, with the
  command that removes it. It never removes it: it may be a checkout you work in.
