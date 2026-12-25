section: Fixes

- A test of the cockpit's tabs no longer fails now and then on « No screens on stack » (six Windows CI runs, about 30
  minutes a rerun): a row highlighted once the test had closed the screens is dropped, as the detail's reads already
  were, and a test makes the race happen each time. `brain tui` itself never met it (`wi-brain-tui-tabs-flaky`).
