section: Fixes

- A night session is denied every way to merge from a shell, not `gh pr merge` alone: `gh pr -R ... merge`, `gh api` on a
  pull request's `/merge` or a repo's `/merges`, and the GraphQL mutations that merge or turn auto-merge on.
- What a night lot's turn leaves running is stopped once the turn has ended, not only when it passes its bound: a tool left
  in the background ran on beside the next lot. It has 630 seconds to end by itself first, so that the jobs the engine
  starts at a session's end (the memory's sync) are not cut; the digest says when something was stopped. On Linux and
  macOS, a program that moved to a session of its own is not seen.
- A lot interrupted after its session said it was done is not run again, and its PRs are listed.
- A long error or note is searched for secrets before it is cut to fit the digest, not after: half a token matched no
  pattern.
- The night's run refuses a Claude Code session whoever calls it, not from `brain night run --apply` alone.
