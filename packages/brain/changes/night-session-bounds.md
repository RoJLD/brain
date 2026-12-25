section: Fixes

- A night session is denied the other ways to merge, not `gh pr merge` alone: `gh -R ... pr merge` and `gh pr -R ... merge`,
  `gh api` on a pull request's `/merge`, a repo's `/merges` or its main branch, `gh api graphql`, `brain ship`,
  `brain decision answer`, `brain views --pr`, and a `git push` to `main` or `master`. These rules read a command's text,
  and are written so as not to refuse one for the words of its message: some spellings get past them.
- What a night lot's turn leaves running is stopped once the turn has ended, not only when it passes its bound: a tool left
  in the background ran on beside the next lot. It has 630 seconds to end by itself first, so that the jobs the engine
  starts at a session's end (the memory's sync) are not cut, and the digest names the programs stopped. A stack the lot brought
  up stays: on Linux whatever its start command left in a session of its own, on Windows the program of one declared
  `detach: true`, unless that program is a shell or an interpreter (`pwsh`, `python`, `node`), which is stopped with the
  rest. On Linux a program that moved to a session of its own is found by a mark in its environment; on macOS only the
  child's process group is seen.
- A turn that ended is no longer held to its bound by a program it left with its output open.
- A lot interrupted after its session said it was done is not run again, and its PRs are listed.
- A long error or note is searched for secrets before it is cut to fit the digest, not after: half a token matched no
  pattern.
- The night's run refuses a Claude Code session whoever calls it, not from `brain night run --apply` alone.
