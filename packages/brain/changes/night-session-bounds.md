section: Fixes

- A night session is denied every way to merge from a shell, not `gh pr merge` alone: `gh pr -R ... merge`, `gh api` on a
  pull request's `/merge` or a repo's `/merges`, and the GraphQL mutations that merge or turn auto-merge on.
- A long error or note is searched for secrets before it is cut to fit the digest, not after: half a token matched no
  pattern.
- The night's run refuses a Claude Code session whoever calls it, not from `brain night run --apply` alone.
