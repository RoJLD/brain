section: Changes

- The inventory's complexity hotspots are split into steps, every new one at complexity 15 or under: `collect` (67
  -> 9: the modules, the scripts, the declared commands and package.json bins, the modules' own commands), `layout`
  (30 -> 13: pyproject.toml read, then setuptools' package-dir and packages), `tests_reach` (26 -> 7), `run_mentions`
  (26 -> 10), `code_stores` (26 -> 13), `edges` (25 -> 7: the `-m` lines, the file names, the command names),
  `module_index` (23 -> 8), `module_evidence` (18 -> 7: the direct vias, then the reach) and `evidence` (16 -> 4);
  no function of the inventory is above 15 any more, and `brain audit --all --json` is byte-identical before and
  after (`wi-brain-engine-debt`, batch 6).
