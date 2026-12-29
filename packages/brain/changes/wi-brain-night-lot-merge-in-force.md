section: Fixes

- The night asks GitHub which pull requests of a lot's branch were merged since it began, after the lot, however it ended,
  and again after each later lot. One that the lot's result does not name, one merged after the gate held it, an open one
  whose auto-merge is armed, or no answer, is in the digest and stops the night: a merge was known only from the lot's own
  word (`wi-brain-night-lot-merge-in-force`).
- The night skips a lot whose brief or worktree changed since it began, or that was made ready since (another lot's session
  may have done it), and one on no branch, whose origin names no GitHub repo, or whose worktree holds a
  submodule checked out or another repository, which it could not watch. An origin by an
  SSH host's alias is named by `gh`. `brain night plan` says it too.
