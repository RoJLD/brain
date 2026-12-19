section: Fixes

- `brain queue apply` (and the cockpit's Apply) no longer stops an installer's `-Apply` after 15 minutes while its last
  step, `brain release verify`, may run a brain's tests for an hour: the run has that step's own limits more, and
  follows them when they move; `-NoTests` leaves the tests' out. Any other command keeps the 15 minutes
  (`wi-brain-queue-apply-install-timeout`).
