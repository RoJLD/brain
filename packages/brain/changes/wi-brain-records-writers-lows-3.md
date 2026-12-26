section: Fixes

- On Windows, a store file written while a program holds its new copy open no longer leaves that copy
  (`<name>.<pid>.tmp`) beside it; `brain queue` and `brain projects` no longer end in a traceback when a project's
  production folder is on another drive than its root (`wi-brain-records-writers-lows-3`). The 0.13.0 entry of
  `wi-brain-refused-advice` said that only a short path needs the feature's repo: the command never needs it, only the
  library call `features.link` does.
