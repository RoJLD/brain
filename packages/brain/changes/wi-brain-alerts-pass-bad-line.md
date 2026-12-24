section: Fixes

- One bad line of a project's own event file no longer stops the alerts pass between its sends and its state, which
  sent every alert of the pass again at the next one: a blank task takes the alert's key as its name, half a surrogate
  pair is written `?`, and a change the history still refuses is said in the pass's lines
  (`wi-brain-alerts-pass-bad-line`).
