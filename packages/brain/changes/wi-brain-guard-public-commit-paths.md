section: Changes

- The commit guards (secrets, conflict markers, a public repo's private terms, the boundary, generated files) read the
  ignored files that a `git add -f` of the same call stages, and `git stage` as `git add`
  (`wi-brain-guard-public-commit-paths`).
