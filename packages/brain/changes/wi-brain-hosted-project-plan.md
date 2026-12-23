section: Added

- A project whose items live in another project's store declares it in the registry, `backlog: {in: <project>[:<store>],
  where: <clause>}` (`brain.hosted`, grammar 1: `{repo: ...}`, `{module: ...}`, `{any: [...]}`, `{all: [...]}`, exact
  matches; a host may be hosted itself, at any depth). `brain wave plan`, `wave propose`, `wave placements` and `brain
  next` plan it from its host's store, filtered, with the host's records and claims; a clause the engine does not know
  refuses the project, a project with neither a store nor a backlog is refused with exit 2, and the wave commands that
  write the host's waves refuse a hosted project. `brain wave plan --open` cuts the lots of the open items in no wave,
  and `--where K=V` narrows a plan; `wave propose` drafts a store with no wave from the first place
  (`wi-brain-hosted-project-plan`).
