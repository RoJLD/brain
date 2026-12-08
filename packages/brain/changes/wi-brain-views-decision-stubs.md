section: Fixes

- A lot's PR carries its decision stubs again (`notes/graph/nodes/_generated_decisions.yaml`, `brain.views.CARRIED`):
  `brain views --unstage`, `brain gate`, `brain ship`'s catch-up and the answers lane left it to the writer, so a PR
  that added an ADR merged a graph that did not load (its `decided_by` edges named a stub main lacked) until
  `brain views --pr` ran (`wi-brain-views-single-writer`).
