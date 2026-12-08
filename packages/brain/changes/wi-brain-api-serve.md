section: Added

- `brain serve`, the brain's resident read API on loopback, the public contract `brain-api/v1` (`brain.readapi`,
  `schemas/brain-api.schema.json`, docs/serve.md; `wi-brain-api-serve`). `GET /v1/health`, `/v1/projects`,
  `/v1/items`, `/v1/items/<id>`, `/v1/queue` and `/v1/decisions/pending`, each `?project=<id>`, answer the command's
  own `--json` document in an envelope `{v, generated_at, project, source_mtime, data}`. Each project's graph is
  loaded once and its answers kept until its files change: a kept read takes milliseconds instead of a command's
  seconds. It is read only, loopback only, and needs the machine's token (all but `/v1/health`). A foreign Host,
  Origin or Sec-Fetch-Site gets 403, and it sends no CORS header. A project of the personal sphere is refused until
  its structure view lands. `--parent-pid` makes it exit with the process that started it. `brain health ipc` probes
  its default port, 8792.
