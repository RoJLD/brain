section: Fixes

- With the usage guard's lift shared between machines (`usage.guard.allow_scope: account`), the hook no longer starts
  two fetches at once on Windows with a Python older than 3.13, whose clock runs a hair behind the files' times: one a
  minute at most, as documented. A clock set back still stops no fetch.
