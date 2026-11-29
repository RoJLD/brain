section: Upgrade

**Set the new `branches` keys only after the pin moves to 0.7.2.** An engine older than 0.7.2 rejects
config.json's `branches.idle_days`, `branches.delete_on_merge` and `branches.archive` under a strict check (CI,
`BRAIN_STRICT=1`), and refuses `alerts: levels: {branch: ...}` in projects.yaml in every mode: declare them once every
machine and the CI run 0.7.2 (`wi-brain-repo-auto-delete-branches`).
