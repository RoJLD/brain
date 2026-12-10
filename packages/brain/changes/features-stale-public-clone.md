section: Fixes

- `brain check` no longer reports the root's `FEATURES.md` stale in a clone of a public repo (config.json
  `public.repos`): it compared the file with the full render while `brain features render --write` writes the
  public one there. The check now asks for the render the writer writes, the full render accepted too unless
  `features.public_strict`, as `brain features render` checks (`commands/_stores.py` `_features_stale`, a test).
