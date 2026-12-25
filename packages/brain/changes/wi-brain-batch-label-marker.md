section: Fixes

- `brain decision answer --batch` takes the exact label of an option whose own text carries « (Recommandé) » or
  « (Recommended) »: the marker was dropped from the answer alone, so such a DDR refused its own labels. Two options
  that the marker alone tells apart are refused by their label, where the one without the marker was taken without a
  word, and take their number, a JSON number (`wi-brain-batch-label-marker`).
