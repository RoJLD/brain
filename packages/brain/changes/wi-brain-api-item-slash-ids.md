section: Fixes

- `brain serve`: `GET /v1/items/<id>` answers an id that holds a slash (a document's, a test's, a workflow's),
  percent-encoded, and one with `=` or `%`; it was a 404. A raw slash, an empty step, `.` or `..` is still refused
  (`wi-brain-api-item-slash-ids`).
