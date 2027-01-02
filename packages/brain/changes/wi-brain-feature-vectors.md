section: Added

- `brain graphs search --meaning QUESTION` answers « do we already have something that does X? », asked as a sentence
  in French or in English: the features, specs, ADRs and DDRs nearest to it, 5 of each kind, by their words and by a
  small multilingual model run on this machine, the two fused. `brain graphs meaning` says what it needs and
  `--apply` fetches the pinned model, each file checked, and encodes the texts; it takes the new extra `meaning`,
  whose install command it prints. Without them the search answers by any word of the question and says so; `brain
  update` keeps the extra. Nothing of yours leaves the machine: the telemetry onnxruntime sends by default is turned
  off ([docs/graphs.md](docs/graphs.md), « Searching by meaning »; `wi-brain-feature-vectors`).
