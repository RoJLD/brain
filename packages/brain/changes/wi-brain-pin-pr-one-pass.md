section: Added

- `brain release pin vX.Y.Z --write` runs the whole mechanical part of a pin PR: after the pin, it sets the features'
  statuses from the release's changelog (`have` once every item that delivers the feature is done and named by the
  changelog up to the tag, `partial` while one is left, never lowered; what is named and not moved is listed with why,
  one already `have` aside), writes the skeletons of the pin's ADR and journal entry, their judgement left TODO, then
  runs `brain sync`, which renders the plugins, the agents' files, the views and the reference. Each step is
  idempotent: a run that stopped says where, and the same command resumes there. Run it with the tag's engine, the only
  one `brain sync` accepts. It now exits 1 when a step fails, and 2 on the default branch even when the pin is there
  already (it did nothing and exited 0), or in a branch cut before the default one got the pin. `--json` gains `base`
  and `steps` (`brain.pinpass`, docs/release.md « 4. The pin and the machines », `wi-brain-pin-pr-one-pass`).
