section: Fixes

- `brain alerts --all` reads the transcripts once a pass. The hooks killed at their timeout were looked for again in
  every transcript of the last day for each project that carries the engine's alerts, so a pass over several such
  projects listed and read the same files as many times. The first project that asks now reads them and the others
  get the same answer; what could not be read is still said to each of them, and nothing is kept from one pass to
  the next. The alerts are the same.
