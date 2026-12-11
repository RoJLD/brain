section: Changes

- A command line imports its own command module alone (`brain.commands._registry.module_of`): `brain item show X`
  reads `brain.commands.item` and none of the other commands; `brain --help`, an alias, a project's plugin and a typo
  still load every module. `brain --version` reads no command module and no config: 857 ms to 62 ms p50 on the
  measuring machine. `brain.cli`, `brain.commands._common` and `brain.plugins` import the rest where it is used, and
  `brain next` and `brain queue` no longer import the cockpit (docs/performance.md, « What is lazy »;
  `wi-brain-cli-lazy-imports`).
