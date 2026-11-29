section: Changes

- `brain wave plan` sizes a round by the smaller of the desktop app's working sessions (config.json
  `usage.guard.app_working`, optional, 5) and the guard's sessions cap, less the coordinator; by the machine's
  test-worker pool over the workers a lot uses (`--workers N`, 4; `--at-once N` still names the PRs verified at once
  instead); and by the sessions one owner message starts (`usage.guard.app_starts_per_message`, optional, 10). It
  names the cap that binds and each lot that waits, with why (« Lots that wait »; `waits` in `--json`); `brain next`
  marks the first round's lots that wait. On a 16-processor machine with the defaults a round holds 4 lots, where it
  held 3 (`wi-brain-wave-plan-app-caps`).
