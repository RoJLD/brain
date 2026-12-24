section: Fixes

- `brain tidy --json` lists the temp folders `--apply` would remove, and those it keeps, as the last entry of its list, in
  the shape of the others: it said nothing of them. The README says which folders go, any folder idle for 48 h under
  `~/.cache/brain-tmp` among them (`wi-brain-tidy-temp-plan-silent`).
