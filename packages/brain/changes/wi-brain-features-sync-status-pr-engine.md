section: Fixes

- A records PR no longer restamps an engine feature (`wi-brain-features-sync-status-pr-engine`): `brain sync`'s
  features step takes a feature's status and `status_pr` only from a merged PR of a repo that delivers it (the repos
  of its CodeRefs, else its `repo` prop, else the store's repo; none known, no PR), never from a planning repo's PR
  that quotes the engine PR's `feat-x: have`,
  and never moves a status backwards (a hand change still can). A feature whose evidence is a PR of another repo takes
  again its own repo's last PR that declares its status or a later one. `brain close --pr` applies the same rule and
  lists what it leaves (`feature left: <id> (<why>)`, JSON `features_left`).
