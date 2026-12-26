section: Fixes

- `brain check --public` lets a line of an append-only file (a journal, a decision log, a graph's nodes) that holds a
  denied term pass when the remote's default branch holds it word for word, and counts it in a note; a new line is still
  refused (`wi-brain-public-check-published-history`).
