section: Changes

- `brain release status` says whether this machine's last verify still speaks of what runs here: `proof` fresh, partial,
  failed, or stale once the engine or the pin moved since (`wi-brain-release-verify-freshness`).
- `install.ps1 -Apply` with a personal brain ends with `brain release verify`, the brain's own tests included (minutes);
  `-NoTests` leaves them out. A check that fails is said and recorded, the install stays. `brain release apply` verifies
  once, after the installer; the first apply from an engine before this release verifies twice.
- `brain release verify` says « passed, partial » and what it left out when pytest is missing or with `--no-tests`, and
  records it.
