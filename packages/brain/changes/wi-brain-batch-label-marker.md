section: Fixes

- `brain decision answer --batch` takes the exact label of an option whose own text carries « (Recommandé) » or
  « (Recommended) »: the marker was dropped from the answer alone, so such a DDR refused its own labels. Two options
  that the marker alone tells apart are refused, with the way to name one (its number), where the first was taken
  without a word (`wi-brain-batch-label-marker`).
