section: Fixes

- The commit and push guards ask far less of a loaded machine. The checkout a folder is in and its main one are read
  from the file system when the shape of its `.git` leaves no doubt (a plain checkout, a linked worktree), and asked of
  git for any other, so a commit guard starts 14 git runs where it started 131; a registry's project that is not on
  the machine starts none. The private ids and titles the `graph` check refuses are kept between processes, store by
  store, in the read index (`<BRAIN_HOME>/cache/index`), behind its class gate: a store the gate refuses is read from
  its files each time, as before (`wi-brain-guard-push-deadline-under-load`).
