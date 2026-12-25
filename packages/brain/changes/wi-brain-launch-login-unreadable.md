section: Fixes

- `brain launch` no longer takes the answer GitHub gives to anybody for a login: where `gh` cannot read the one it holds
  (a locked keyring), the `github` step is a gesture left and the clones wait. It said `done` where any login passes
  (`wi-brain-launch-login-unreadable`).
