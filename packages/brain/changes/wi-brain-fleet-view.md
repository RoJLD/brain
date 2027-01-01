section: Added

- `brain status --machines` shows each machine's engine version, the version wanted and the date of its last news. Each
  machine publishes its own on its branch of the seat stream, at the fetch the session start already runs: those facts
  and the machine's name, nothing else. Nothing is published until `config.json` declares `coordination.stream`, and
  never to a repository `public.repos` lists; once it is declared, the session start also runs the first fetch of a
  machine that never used `brain msg`. A silent machine keeps its last version and its date; a declared one that never
  wrote says no news yet (`wi-brain-fleet-view`).
