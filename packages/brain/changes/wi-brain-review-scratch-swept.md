section: Added

- A review's copies and mutants go under `~/.cache/brain-tmp/review-<pr>/<owner>-<repo>/` (docs/review.md, « Copies and
  mutants »), which `brain review stamp --pr` sweeps once the review is recorded; what it keeps (a process works there,
  a `.env`, a database, a git worktree or a clone with work of its own, the stamp's own note) is said with its reason.
  On Windows and macOS, where no process table says who works there, the whole folder stays. `brain tidy` also
  removes a review's clean worktree left detached on the head of a merged or closed PR that no branch holds any more,
  as `gh pr list` says; without gh's answer it stays (`wi-brain-review-scratch-swept`).
