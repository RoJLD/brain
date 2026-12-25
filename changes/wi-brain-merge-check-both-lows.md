section: Fixes

- `research_graph.yamlio.loads` can read a date that does not exist as its text (`bad_dates_as_text`), for `brain
  merge-check`; every other reader refuses it as before (`wi-brain-merge-check-both-lows`).
