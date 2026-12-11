section: Fixes

- A store that config.json `classes.stores` declares by a machine path (`$BRAIN_HOME/...`, `~/...`) now takes that
  store's class in `brain graph export` and `brain graphs search` (`brain.jsonld.store_class`); it was read as
  private, even when declared sealed. A file that both a glob and a machine path cover takes the stricter of the two
  classes (`wi-brain-graphs-search`).
