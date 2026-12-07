section: Added

- Claims across seats (`wi-brain-claims`): `brain claim ITEM... [--lot NAME] [--branch B] [--note TEXT]` claims items
  for this session's seat as create-only refs `refs/claims/<project>/<item>` on the planning repo's remote, each a
  root commit holding `claim.json` (`claim/v1`); all or none, the holder named when an item is taken. `--renew`,
  `--release` (this session's claims without ITEM) and `--break` (a claim whose lease has run out) move or delete a
  ref from the sha it holds, each a compare-and-swap. `brain claims [--all] [--fresh] [--json]` lists them, cached a
  minute. A 6 h lease (`--lease-hours`), renewed detached by the Stop hook once half of it has gone. config.json
  `coordination.claims` (`on`, `off`; owner-only; set it once every machine runs this release); unset, on from two
  seats declared on this machine, off with one: nothing changes at one seat. On, claims fail closed (no seat, an
  unreachable or refusing remote: exit 2); a public planning remote is refused. Under the floor, a push under
  `refs/claims/` typed in a session, or a `gh api` write of one, is refused (check `claims`).
