section: Fixes

- `brain queue apply` no longer stops the `-Apply` of a brain's installer after 15 minutes while its last step,
  `brain release verify`, may run the brain's tests for an hour: the run has that step's own limits more, read for the
  brain the installer verifies (`-Personal`, else the brain whose own installer it is, else the personal one), and
  follows them when they move; `-NoTests` leaves the tests' out. Any other command, a project's own
  `install.ps1` included, keeps the 15 minutes (`wi-brain-queue-apply-install-timeout`).
