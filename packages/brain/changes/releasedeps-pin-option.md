section: Fixes

- A pin of `config.json` (`engine.pin`, or one the file's history holds) that looks like an option is no longer passed
  to git when the pinned release is read (`brain next`, `brain wave plan`, the alerts): the releases read « not
  checked », with the reason, as for a tag the clone does not hold.
