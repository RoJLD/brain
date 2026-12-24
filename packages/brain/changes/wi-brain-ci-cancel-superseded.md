section: Changes

- The engine's CI (`.github/workflows/ci.yml`) cancels the run of a pull request's head as soon as a push replaces it:
  such runs held the queue of the pull requests waiting to merge. A run of `main` or of a tag is never cancelled, and
  the merge gate reads the new head's checks only (`wi-brain-ci-cancel-superseded`).
