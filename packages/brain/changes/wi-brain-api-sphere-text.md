section: Fixes

- `brain serve`: `/v1/queue` leaves out, subject included, a message to the owner that names an item of the personal
  sphere, whatever project it was filed under; a project whose class floor is no class (mistyped, empty, or a later
  engine's) is treated as confidential by every read that hides the personal sphere (`wi-brain-api-sphere-text`).
