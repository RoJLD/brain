section: Added

- `brain graphs pin PROJECT --from CLONE --ref REF [--graphs PATH] [--lenses PATH]` reads an access: read project's
  graph registry (a `graphs` list) and lens registry (a `lenses` list) from a local clone at a commit with `git show`
  only, checks their shape and pins them to `$BRAIN_HOME/atlas/<project>.json` (format v 1, written atomically;
  nothing written on a refusal). `brain graphs --atlas --all` reads the copy as that project's entries: each graph
  of kind `registry` (`graph:<project>/registry/<id>`: its name, criticality and path), each lens of kind `lens`
  (`graph:<project>/lens/<name>`: its family, and a new entry key `lens` with its meaning and colour dimension),
  with the relations `projects` (a graph and its lenses) and `derives` (a graph and the one its registry derives
  from it), `unknown` as pinned. The atlas's keys gain `lens` and the kinds `registry` and `lens` (atlas 1,
  additive); `$BRAIN_HOME/atlas` is a new engine store, sealed (spec-brain-graph-atlas, GA-4; docs/graphs.md
  « A read project's registries »).
