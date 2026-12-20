section: Changes

- `brain release apply` fast-forwards the brain's own checkout before it reads the pin, by the engine clone's rule (on
  its default branch, clean, in no merge or rebase; never switched, reset or stashed): once the pin PR merged, the one
  command installs the release on any machine, with no `git pull` and no path. A checkout it cannot move is said and
  left, and the install refused when its pin is not the default branch's; an agent's session, a run
  with no terminal nor `--yes`, and `--offline` pull nothing (`wi-brain-release-apply-pulls`).
- An engine clone ahead of its remote is said up to date « with commits of its own », no longer « fast-forwarded » to
  an older commit (`brain refresh`, `brain release apply`).
- Neither fast-forward writes over a local file any more: git itself refuses it (`--no-overwrite-ignore`), one it
  ignores included, whatever the kind or the case of the path the remote brings, and from a brain kept in a folder of
  its repository; the paths are named and the checkout left as it is.
- A fast-forward that git stops half way (a file another program holds open, on Windows; the deadline) is said as it
  is, HEAD and the files read again: how many paths differ, and the command that keeps them all aside
  (`git stash push --include-untracked`), or none where a stash would not hold. `brain release apply` then installs
  nothing.
- `brain release apply` refuses a pin that `config.json` holds as an uncommitted change (HEAD pins another): the rest
  of the checkout may be older than it. Any other changed file still stops nothing. The default branch's pin is read in
  the brain's folder, for a brain kept in a folder of its repository too.
