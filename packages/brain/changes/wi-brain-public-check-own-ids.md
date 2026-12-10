section: Fixes

- `brain check --public` and the public commit guard let a public brain's own decisions pass
  (`wi-brain-public-check-own-ids`): an ADR's or a DDR's id and an ADR's title held by a store that lies inside a
  checkout of the public repo itself (an own project's `notes/graph`, pushed with it) are public already, so they pass
  in that repo, and its commit guard accepts a new ADR; the store of an own project beside the repo (the private brain
  that decides for a public engine) stays private, and an id another store holds too is still refused
  (`brain.privateids.published_stores`).
- A denied term inside a longer public name passes: `acme` inside `acme-tools` once `acme-tools` is in
  config.json `public.public_names` (or is the name of a `public.repos` entry), in every spelling of its separators; the
  bare term and a term longer than the public name are still refused, by the check and the commit guard alike
  (`brain.public.Rules.denied`).
- The engine's renderings name no item of its own backlog: the Claude hooks' comments (`plugins/<plugin>/hooks/*.sh`
  once rendered) and the header of `notes/scopes_graph.md` no longer cite `wi-brain-...` or `les-brain-...` ids, which
  a public brain's check refused as another project's private ids (a test reads the hooks and the templates).
