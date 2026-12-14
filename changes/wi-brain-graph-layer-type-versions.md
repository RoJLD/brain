section: Added

- A layer file may say when each of its node types joined it: `since: {Type: N}`, a version from 1 to the layer's
  own (a type it does not name joined at version 1). A store whose layer holds the types of an older version is that
  layer at that version: `research_graph layers add` of a layer that requires it adds it beside it, recording the
  version it holds, `layers upgrade` says « v1 by its types » and grows it, and `layers --json`'s `store` carries each
  present layer's `versions`. A layer to add whose edges name a type of a later version the store lacks is refused
  with the upgrade to run first. The catalogue's `decisions` says `since: {Assumption: 2}`: a store as 0.7.1 wrote it
  (decisions at v1) takes `settings` without a rename (`wi-brain-graph-layer-type-versions`).
