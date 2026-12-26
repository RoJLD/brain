section: Fixes

- The night compares a lot's whole worktree when the lot's folder is inside it, sees a file put in the folder of a
  submodule not checked out and a repository made over tracked files, and no longer skips a lot because a file was held
  at one reading only. A skip names the first paths or configuration keys that changed (`wi-brain-night-watch-lows`).
- An origin on another host (GitHub Enterprise) no longer passes for the repo of that name on github.com. After a lot,
  its own branch is asked about first, and the lots left unasked are named; a pull request in another lot's row is no
  longer listed as never gated; a merge made after a night was killed is no longer said made during the next one.
