section: Fixes

- On Linux `brain tidy` and `brain close` no longer keep a finished worktree because a process names the one beside it
  (`x-2` held `x`), nor because the shell that called them names it (`cd / && brain close ...`): a shell that only waits
  for the command holds the folder it stands in, no longer the ones its command line names. One that the asking
  session was itself started in still stays, and the reason now says that `cd` does not free it: another session's pass
  removes it once this one is closed (`wi-brain-tidy-holds-too-much`).
