section: Changes

- A child session that stopped for 3 hours or more with commits or files that are nowhere but in its folder is an alert
  at level `error`, which the default route sends to the phone, once; it was a `warn`, which told no one. Stopped with
  its work pushed it stays a `warn`, and a child whose turn ended stays an `info`. A pass that cannot read the folder or
  the transcript keeps the alert as it was last known, so a slow disk neither closes it nor rings again. A child whose
  repo's path holds a space is no longer missed. `levels: {child: warn}` in a project's `alerts:` brings the old level
  back (`wi-brain-stalled-lot-reach`).
