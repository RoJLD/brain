section: Added

- `brain launch` has a `claude` step: whether Claude Code is logged in on the machine and until when (with the days left
  once they are under 14), with `claude auth login` as the gesture when it is not. It never reads the account or a key,
  and asks for nothing where the desktop app brings its own login ([`docs/launch.md`](docs/launch.md)).
