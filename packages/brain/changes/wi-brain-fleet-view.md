section: Added

- `brain status --machines` shows each machine's engine version, the version wanted and the date of its last news. Each
  machine publishes its own on its branch of the seat stream, at the fetch the session start already runs: those facts
  and the machine's name, nothing else. Nothing is published until `config.json` declares `coordination.stream`, and
  never to a remote whose URL ends with the `owner/name` of a repository `public.repos` lists; once it is declared, the
  session start also runs the first fetch of a machine that never used `brain msg`. A silent machine keeps its last
  version and its date; a declared one that never wrote says no news yet (`wi-brain-fleet-view`).
- The seat stream refuses a repository `public.repos` lists behind an SSH host alias, a port or another case of its host
  too, and a `coordination.stream.sync` that is neither unset nor `on` (`false`, `OFF`) keeps everything on the machine,
  as `off` does (`wi-brain-fleet-view`).
