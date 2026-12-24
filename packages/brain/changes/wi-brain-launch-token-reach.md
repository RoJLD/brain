section: Changes

- `brain launch` no longer says `done` for a GitHub login wider than the machine: an account's login, a token that reads
  private repos other than the machine's (how many is said, never which) or one with no expiry is a gesture left. It
  holds where the recipe says `github: token`, and now on a Linux machine whose recipe says nothing: such a machine,
  settled before, may show this step as `todo` again. Cut the token's list on GitHub, declare the `projects` the machine
  does hold, or say `github: login` on a Linux PC of your own. When GitHub does not answer, the step is `unknown`. The
  clones no longer wait for a login that works ([`docs/launch.md`](docs/launch.md), « A login wider than the machine »,
  `wi-brain-launch-token-reach`).
