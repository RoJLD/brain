section: Upgrade

1. **Set the guard's deadlines only after the pin moves** (optional): `guards.deadlines` and `guards.deadline_fail`
   in `config.json` are new keys; an engine older than 0.7.2 notes them, and its strict check (CI, `BRAIN_STRICT=1`)
   refuses a file that holds them. Without them the guard applies its defaults (shell 17 s, edit 5 s, tool 6 s, commit
   and push 25 s); after a week of 0.7.2 events, `brain perf --categories --propose` prints values from the history
   (`wi-brain-guard-soft-deadline`).
