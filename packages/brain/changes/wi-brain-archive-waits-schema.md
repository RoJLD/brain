section: Fixes

- config.json's schema knows `guards.archive_waits` (a boolean, off by default; `wi-brain-archive-waits-schema`):
  0.10.0 shipped the archive gate without its key, so `brain check` and `brain config --check` refused a config.json
  that turned it on. The key is owner-only like every `guards.*` key (`brain config set` refuses it): the owner sets it
  by a reviewed PR to config.json (docs/guards.md, « The archive gate »).
