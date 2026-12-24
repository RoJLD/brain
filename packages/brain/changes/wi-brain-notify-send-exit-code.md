section: Fixes

- `brain notify send --help` and `docs/alerts.md` say what its exit code means: 1 when every channel failed or is not
  set up, 0 when one delivered and also when nothing was due (no route, held by a quiet, throttled, off). The help said
  1 when nothing was delivered (`wi-brain-notify-send-exit-code`).
