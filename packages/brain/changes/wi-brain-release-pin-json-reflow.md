section: Fixes

- `brain release pin --write`, `brain update` and `brain migrate` keep the layout of what they do not change in a JSON
  file: a one-line array or object of `config.json` stays on its line, where it was written back one item per line and
  showed in every pin PR's diff. A member they add takes the layout of its container.
  A missing final newline and mixed line endings stay too, where they were made regular
  (`wi-brain-release-pin-json-reflow`).
