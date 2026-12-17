section: Added

- `lifecycle.report/v1`: the one JSON document a brick's lifecycle verb prints (`status`, `install`, `update`, `verify`,
  `rollback`, `uninstall`), with its three exit codes (0 done, 1 failed, 2 refused), in the contract registry
  (`lifecycle-report`, docs/lifecycle.md, `brain.lifecycle`, `wi-brain-lifecycle-report-format`). A step that did not run
  has `ok: null` and says why; a run that passed without it is `partial`. A reader ignores a key it does not know and
  refuses a higher `v` by name.
- `brain release verify --json` prints it in place of its own record (`checks` are now `steps`, `pin` is `desired`), its
  progress on stderr; without a planning brain it prints a refusal (exit 2, as before). `verified.json` keeps its shape.
