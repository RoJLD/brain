section: Changes

- `brain wave plan` converges colliding items under a ceiling (`wi-brain-wave-plan-convergence`, LC-3): items share a
  lot only on a **code** file (a log, graph YAML, a generated file, a registry or a doc counts with the hot files), at
  most 3 items and 4 size points a lot (S 1, M 2, L 4, XL 8; config.json `wave_plan.max_items` and
  `wave_plan.max_points`, read by `brain.lotpolicy`, a bad value said on the plan's head; the old cap of 8 items gone),
  each lot with its points and its brief's budget (400k up to 2, 600k up to 4); a code file 4 items or more say they
  edit is named a monolith candidate with its split item proposed; an item with no strong entry gets the code files
  its module's last 5 merged PRs touched (« Surface from module history »: possible conflicts, never a lot); a
  startable S item older than 14 days whose surface lies inside a lot's is carried with it (LC-4). `brain wave
  propose` and `brain plan views` cut under the same ceiling, `propose`'s lots with their points and budget. `--json`
  adds `ceiling`, `carried`, `monoliths`, `module_history`, `config_errors` and each lot's `points`, `budget` and
  `carried`.
