section: Added

- A session is told when `/tmp` or the home disk passes 70 % of its space or inodes: at its start or resume, and after a
  tool call when it happens meanwhile, once per session, then again past 85 % and 95 %. No model, no process: a stat per
  filesystem, by the hooks already there; the budget watch's hook now starts its Python every ten minutes at the latest.
  `brain doctor`'s line covers the home disk too, and both count as
  `df` does: a disk whose last blocks are root's reads full (`wi-brain-temp-full-alert`).
