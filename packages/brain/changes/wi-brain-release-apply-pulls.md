section: Changes

- `brain release apply` fast-forwards the brain's own checkout before it reads the pin, by the engine clone's rule (on
  its default branch, clean, in no merge or rebase; never switched, reset or stashed): once the pin PR merged, the one
  command installs the release on any machine, with no `git pull` and no path. A checkout it cannot move is said and
  left, and the install refused when its pin is not the default branch's; an agent's session, a run
  with no terminal nor `--yes`, and `--offline` pull nothing (`wi-brain-release-apply-pulls`).
- An engine clone ahead of its remote is said up to date « with commits of its own », no longer « fast-forwarded » to
  an older commit (`brain refresh`, `brain release apply`); and one named by a folder inside its repository is compared
  whole, so that a fast-forward never writes over a file git ignores there.
