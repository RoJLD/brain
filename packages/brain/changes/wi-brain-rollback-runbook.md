section: Added

- `docs/release.md` has a « Rollback » section: the steps the rollback drill of 2026-12-01 proved to go back to the
  tag before the pin (check that it reads the brain, a venv at the tag, the pin and the shim's `PIN` moved back by
  hand, `brain sync`, `brain check` and `brain record check` with it, the machines, the way forward with
  `brain release pin`); `brain release pin`'s refusal of a tag before the pin points at it,
  `docs/release.md#rollback` (`wi-brain-rollback-runbook`).
