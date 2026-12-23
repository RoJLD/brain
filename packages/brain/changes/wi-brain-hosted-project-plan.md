section: Added

- A project whose items live in another project's store declares it in the registry, `backlog: {in: <project>[:<store>],
  where: <clause>}` (`brain.hosted`, grammar 1: `{repo: ...}`, `{module: ...}`, `{any: [...]}`, `{all: [...]}`, exact
  matches; a host may be hosted itself, at any depth). `brain wave plan`, `wave propose`, `wave placements` and `brain
  next` plan it from its host's store, filtered, with the host's records, claims and items as context; a backlog that
  cannot be resolved (a clause the engine does not know, a host not loaded, a cycle) is refused with exit 2, and the
  wave commands that act on whole waves (`add`, `close`, `check`, `close-merged`, `rename`, `import`, `retro`) refuse a
  hosted project and name its host. `brain check --all` checks the key and resolves the host chains. `brain wave plan
  --open` cuts the lots of the open items in no wave, and `--where K=V` narrows a plan (a narrowed plan says to close
  its merged items by hand). The host's lifecycle types a slice's items: a merged item of a life host stays open to its
  owner, as the host's `close-merged` leaves it. `wave propose` drafts a store with no wave from the first place
  (`wi-brain-hosted-project-plan`).
