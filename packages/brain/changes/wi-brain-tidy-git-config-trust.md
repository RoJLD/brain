section: Fixes

- `brain tidy` starts no command that a repository found in a temp folder names. A repository's own config can: its
  `git status` runs a `filter.<x>.clean`, a partial clone fetches what it lacks by `core.sshCommand`, so a pass that
  asks git there, as this release's does (0.12.1 asked git nothing about the temp folders it swept), could run the
  command of an archive unpacked with a made-up `.git`. The config is read as data first, and the folder stays, its
  reason naming the key, when it sets one that no ordinary clone has, or is another folder's; nothing is ever fetched,
  and each submodule is asked the same way. A listed worktree whose `.git` is no longer the one its repository made
  stays too, and `brain review stamp --pr` removes the worktrees of the repository it stamps only
  (`wi-brain-tidy-git-config-trust`).
