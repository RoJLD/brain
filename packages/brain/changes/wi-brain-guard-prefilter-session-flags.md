section: Fixes

- The guards read three calls they left to pass: a `claude` command whose option that starts a session with fewer guards
  sits in a variable, an array or the words another command gives it; and, with `guards.egress.on`, the address a Monitor
  opens. A prompt held in a variable still passes. In a command that needs one of these options, write it in plain words
  (`docs/guards.md`; `wi-brain-guard-prefilter-session-flags`).
