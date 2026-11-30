section: Changes

- The inventory's complexity hotspots are split into steps, every new one at complexity 15 or under: `collect` (67
  -> 9: the modules, the scripts, the declared commands and package.json bins, the modules' own commands), `layout`
  (30 -> 13: pyproject.toml read, then setuptools' package-dir and packages), `tests_reach` (26 -> 7), `run_mentions`
  (26 -> 10), `code_stores` (26 -> 13) and `edges` (25 -> 7: the `-m` lines, the file names, the command names);
  `brain audit --all --json` is byte-identical before and after (`wi-brain-engine-debt`, batch 6).
