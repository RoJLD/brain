section: Changes

- `brain next` ages its rank: an open P2 or P3 item climbs a quarter of a priority band per full week of age beyond
  14 days, one band at most, and never passes a P1 (an aged P2 ranks after every P1); its age runs from
  `props.created`, else from the first commit that added its node (one cached `git log` over the store);
  `--explain` says the climb (`aged 71 d (created 2026-10-01): P3 -> band 2`) and `--json` the settings under
  `ageing` and each row's `rank.aged` and `rank.age` (`brain.ageing`, `wi-brain-next-ageing`).
