# The tenant export: what a hosted team's brain tells its operator

(`wi-brain-tenant-export`; the schema is `brain/schemas/tenant-export.schema.json`, the contract `tenant-export` of
`brain contracts`.)

A tenant is another brain, with its own root, registry and keys. The operator that hosts it mounts it opaque in
`projects.yaml` (a `tenant:` entry) and reads nothing inside. One file crosses that border: the **tenant export**,
written by the tenant's brain. This page is the contract of that file, so that either side can be replaced: another
writer in the tenant's instance, another console at the operator's.

**What exists today.** The format and its schema. The engine has neither the writer (a command that exports a tenant) nor the
reader yet: `brain status --all` says whether the declared file is there and when it was last written, without opening
it.

```json
{"v": 1, "tenant": "team-z", "at": "2026-11-30T22:00:00Z",
 "state": {"engine": "v0.2.0", "tier": "lite", "health": "ok", "last_session": "2026-11-30",
           "backup": "2026-11-28", "support_access": 0},
 "metering": {"period": "2026-11", "sessions": 41, "seats": 4, "storage_mb": 820, "gpu_hours": 0,
              "tokens": {"input": 120000, "output": 45000, "cache_read": 9100000, "cache_write": 610000},
              "cost_api_usd": 312.4},
 "alerts": [{"level": "error", "code": "backup-stale", "since": "2026-11-28"}]}
```

Each key's meaning, type and bounds are its description in the schema. Every key above is always there: `null` says
unknown, `0` says measured.

## What a writer does

1. It writes **these keys and no other**. The list is closed: a name, a path, an item id, a project or a message of
   the tenant never leaves by this file. An alert is a code, a seat count is a number.
2. It counts on the tenant's own ledgers, for one month (`metering.period`), as totals since the month's first day. A
   later export of the same month replaces the earlier one.
3. It writes a temporary file beside the target, then renames it, so that a reader never sees half a document.
4. It keeps the file where the tenant can read it before it leaves.
5. It **pushes** it to the drop point the operator declared. The operator never fetches it from the tenant's storage.

## What a reader does

1. It reads the file named by the mount, and nothing else of the tenant:

   ```yaml
   team-z:
     title: Team Z
     tenant: {export: tenants/team-z/export.json}   # absolute, ~, or relative to $BRAIN_HOME
   ```

2. It refuses a `v` above the one it knows, by name, and keeps the last export it read.
3. It drops every key the schema does not name and says how many (« 1 key outside the contract dropped »): that count
   shows a writer set wrong. It never prints the dropped key's value.
4. It counts an alert whose code it does not know, and prints none of its text.
5. It refuses an export whose `tenant` is not the one it expects at that drop point.
6. No file, or an old `at`, is a state to show (`export-late`), never an « ok ».

## The alert codes

| code | open when |
|---|---|
| `engine-skew` | the tenant's engine is not the version the platform asks |
| `backup-stale` | the last backup that succeeded is older than the platform's limit |
| `instance-down` | the instance does not answer its health probe |
| `quota-80` | a quota of the period is used at 80 % or more |
| `quota-100` | a quota of the period is used up |
| `vault-missing` | the instance has no vault, or its key is not there |
| `guard-tamper` | the tenant's isolation check failed, or a managed guard was changed |
| `export-late` | no export arrived within the platform's delay: the operator's reader raises it, since a silent writer cannot |

The levels are the event schema's: `info`, `warn`, `error`, `critical`. The limits behind each code (how old, which
quota) are the platform's settings, not this format's.

## Versions

A key added keeps `v` at 1, and so does a new alert code or health value: rules 3 and 4 above read them. A key renamed,
removed, retyped or given another meaning is `v` 2. `tests/fixtures/formats/tenant-export/v1/` holds two documents to
test a writer or a reader against: `older.json`, valid as it is, and `newer.json`, which carries keys this version does
not name. In Python, `brain.schema.validate("tenant-export", doc)` checks a writer's document (strict), and with
`mode="read"` returns the unknown keys instead of refusing them.

**Left open.** The export is not signed: until it is, an operator could make one up and a tenant could deny one, so it
proves no invoice. A signature would be an added key or a file beside it. The transport (a synchronised folder, an HTTP
request) is not part of the format either.
