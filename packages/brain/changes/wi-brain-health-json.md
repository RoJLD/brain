section: Added

- `brain health --json` (with `--all`, `--project P` or names) prints the stacks' states as one versioned document, for
  a program that shows what runs: per stack its `id`, `project`, `state` (`OK`, `DOWN`, `STALE`, `OFF`), `known`
  (false when its check gave no verdict, so that a fault is told from what is not known), `why` and `at`, the time it
  was read; beside them the projects whose stacks are not read, and why: a root that is not on this machine or does not
  answer, an entry the registry does not load, or the personal sphere, whose stacks the document never checks nor
  shows (one fixed line names the project, nothing else of it; `brain health`, in the owner's own terminal, still
  reads them). A
  check that fails, waits too long or answers something else than HTTP is never `OK`, and one such stack does not cost
  the others their row. Stacks only: the code index and the machine's own checks stay in the text, which does not
  change, nor do its exit codes (docs/formats.md, « Out: the stacks' health »; the contract `stack-health`;
  `wi-brain-health-json`).
