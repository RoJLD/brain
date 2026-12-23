section: Fixes

- `brain next`, `brain wave plan` and the alerts no longer hand `config.json`'s `engine.pin` to git as it is: a pin that
  starts with `-` (say `--output=FILE`), now or in the file's history, was read by `git log` as an option. No such pin
  reaches git; the releases then read « not checked », with the reason.
