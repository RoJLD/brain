section: Fixes

- A source of `brain alerts` that could not be read no longer closes its alerts: a scheduler that timed out, a stacks
  file gone, an audit that failed, a repo or a declared event path that is not on this machine, or `--quick`, made the
  pass write and announce « resolved » for alerts that were still open, then hold back their return. They stay open as
  the last pass left them, in the pass and in every view, until their source is read again; `brain alerts resolve KEY`
  closes one whose source will not come back. What could not be read is named: `unread` in `brain alerts --json`, « not
  read » in the text, `brain status` and the cockpit. One project's `alerts:` or `notify:` file that is wrong no longer
  stops the pass of the others; a `stacks:` one leaves every project's stacks unread, and no longer ends the pass
  (`wi-brain-alerts-unread-source-closes`).
