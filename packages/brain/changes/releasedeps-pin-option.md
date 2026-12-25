section: Fixes

- A pin of `config.json` that looks like an option is no longer passed to git as one when the pinned release is read
  (`brain next`, `brain wave plan`, the alerts). For `engine.pin`, the releases read « not checked », with the reason,
  as for a tag the clone does not hold; one that only the file's history holds is skipped, and an item that it or the
  pin after it brought counts from its done day.
