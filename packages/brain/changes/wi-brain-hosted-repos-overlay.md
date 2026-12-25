section: Added

- A store's plan reads the repos of the projects it hosts (`backlog:` in the registry): `brain wave plan`,
  `propose` and `brain next` (`--all` too) count done what merged there, `brain wave close-merged` closes it, the files hot by history and `brain
  collisions` read them too. No new key: a hosted repo, whose tags are its own versions if it has any, is
  read from the day the wave before was reached (`props.reached`), and the range says so; without that day, by its
  tags or `--since` (`wi-brain-hosted-repos-overlay`).
