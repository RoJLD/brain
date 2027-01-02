section: Added

- `brain serve` answers what the cockpit shows, for a page or an app to read: `/v1/status`, `/v1/next`,
  `/v1/milestones` (the tree, the trajectories and the path), `/v1/forecast` (the last one saved), `/v1/features`,
  `/v1/journal?last=N`, `/v1/adr/<id>`, `/v1/specs/<id>` and `/v1/cockpit` (its panels as counts and states), each
  for one project. Each is the command's own `--json` document, or says what it left out. A project of the personal
  sphere is still answered by `/v1/structure` alone, and a text that names one of its nodes is left out whole. The
  paths are added to `brain-api/v1` (docs/serve.md; `wi-brain-api-reads`).
