section: Added

- `brain init --public` (and `brain project new --floor public`, which passes it): a brain whose own repo will be
  public, such as an app's brain kept in its public repo. Its files say « the owner », never the owner's name (the
  rules, CLAUDE.md, README.md, boundary.yaml, the marketplace's owner), and its stores' `schema.yaml` has no `owner:`
  line (`brain.config.owner` falls back to `identity.owner`); config.json alone names the owner, in `identity` and in
  its deny list (`wi-brain-public-check-own-ids`).
