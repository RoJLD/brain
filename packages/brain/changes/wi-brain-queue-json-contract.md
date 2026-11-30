section: Added

- `brain queue --json` is a declared contract for a program that reads the owner's queue: each project's document
  carries `v` (1) and each entry its `project`; `schemas/queue.schema.json` names the keys that keep their name, type
  and meaning under that `v` (`id`, `kind`, `title`, `minutes`, `due`, `band`, `score`, `item`, `how`, `held[].p50`,
  `project`), and a reader ignores any other key; fixtures, a contract test and docs/formats.md, « Out: the queue
  document » (`wi-brain-queue-json-contract`).
