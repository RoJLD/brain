section: Added

- `brain items --json` rows carry `props`, the item's props in full (`{}` without any; `wi-brain-items-json-props`),
  so a program ties items to its own parts (a map's `props.map`) without one `brain item show` per item; `brain
  serve`'s `/v1/items` carries them too. They are the brain's own graph data, printed only to the local caller, as
  `brain item show` prints them. An additive key: none of the old ones moves.
