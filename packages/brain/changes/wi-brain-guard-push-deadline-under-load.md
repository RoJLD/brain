section: Fixes

- The commit and push guards ask far less of a loaded machine. The checkout a folder is in and its main one are read
  from the file system when the shape of its `.git` leaves no doubt (a plain checkout, a linked worktree), and asked of
  git for any other: the guard of a commit in a public repo starts 14 git runs where it started 131, the guard of a new
  branch's push 32 where it started 122, and a registry's project that is not on the machine starts none
  (`wi-brain-guard-push-deadline-under-load`).
