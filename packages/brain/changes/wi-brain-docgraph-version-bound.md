section: Fixes

- `brain docgraph validate` refuses a document whose `schema` states a version of thousands of digits, where it
  stopped on a Python error (`wi-brain-docgraph-version-bound`).
