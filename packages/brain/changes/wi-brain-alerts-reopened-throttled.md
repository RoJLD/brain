section: Fixes

- An alert that closes and opens again at the same level within the throttle (60 minutes by default) is sent once the
  throttle is over, if it is still open: it was held back and never sent, so the last message said « resolved » for an
  alert that was open. The « resolved » message of an alert that was delivered is no longer held back by the throttle
  either, and an alert that a quiet's sum-up told is said resolved when it closes. An alert that never closed is not
  sent twice when its level falls and rises again within the throttle. A message stamped in the future, after a clock that was set back, holds nothing back. The first pass after the
  upgrade sends once each open alert that an older one had left `throttled` (`wi-brain-alerts-reopened-throttled`).
