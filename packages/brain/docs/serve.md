# The brain's read API: `brain serve`

`brain serve` (`brain.readapi`, `wi-brain-api-serve`, spec-brain-frontend §2) keeps the brain loaded in one process and
answers reads on loopback in JSON, under the public contract `brain-api/v1`. A page or an app reads the brain live
through it. Running the `brain` command once per read costs a process start and a full graph load each time: 6 to 42 s
per view on a loaded machine. The server loads each project's graph once and keeps its answers. A kept answer comes
back in tens of milliseconds. A change to the project's files is picked up within `--watch` seconds.

The server is read only: GET and HEAD, no endpoint runs a command, writes a file or answers a question. It starts no
service. It runs in the foreground of whoever launched it, and an always-on or logon start is the owner's decision.
The hub page's bridge starts it as its child while the page is served and passes `--parent-pid`, so it exits with
the bridge.

## Running it

```bash
brain ipc token --init           # once per machine, the owner's gesture: the server never runs without the token
brain serve                      # 127.0.0.1:8792, the project of the current folder as the default
brain serve --port 0 --parent-pid 4242 --watch 2
```

Once bound, it prints one JSON line on stdout for the process that started it, `{"v": "brain-api/v1", "url":
"http://127.0.0.1:PORT", "pid": N}`. It logs the request line and the status on stderr, never a header. When it
starts, it reads the default project's items and queue, so the first page waits less.

| Flag | Default | What it does |
|---|---|---|
| `--host` | `127.0.0.1` | the loopback address to bind (`::1` and `localhost` too); anything else is refused, exit 2 |
| `--port` | `8792` | the port; `0`: any free one, named on stdout |
| `--watch` | `2` | seconds between two looks at the watched files |
| `--parent-pid` | none | exit when that process has exited |

## The endpoints

Every endpoint takes `?project=<id>`: a project of the registry, looked up by its id and never used as a path. Without
it, the read is of the project the server runs in. A parameter the endpoint does not take, a single one given twice
or a malformed value is a 400. A repeatable filter is given once per value: `?status=todo&status=doing`.

| Path | `data` | Parameters |
|---|---|---|
| `/v1/health` | `{engine, api, graph_loaded}`: the engine's version and whether a graph is loaded; served **without the token** | none |
| `/v1/projects` | `{default, projects: [{id, title, personal}]}`: the registry. A project of the personal sphere carries `{id, personal: true}` only | none |
| `/v1/items` | `brain items --json`'s rows, each with the item's `props` in full | `status`, `priority`, `prop` (`K` or `K=TEXT`), `type`, `milestone` (repeatable); `text`, `wave`, `repo`, `all` (`1`: every status), `limit` |
| `/v1/items/<id>` | `brain item show --json`, `history` null (git is not read); the id is one step of the path: its slashes percent-encoded (`doc%3Aapp%3Adocs%2Fguide.md`), a `%` as `%25` | `project` |
| `/v1/queue` | `brain queue --json` v1 without the transcripts' denied calls (`--no-transcripts`) | `project`; `all=1`: every project's documents, as `--all` |
| `/v1/decisions/pending` | `brain decision pending --json` | `project`; `all=1`: every project's |
| `/v1/structure` | `{items: {todo, doing, blocked, done, dropped, other}, milestones: {total, reached}, decisions: {waiting}}`: the project in counts. `other` counts the items of a status this engine does not know; `waiting` is null when a store's pending list could not be read | `project` |

`all=1` reads every registered project outside the personal sphere whose root exists on this machine.

### The envelope and the error

```json
{"v": "brain-api/v1", "generated_at": "2026-12-08T15:00:00Z", "project": "demo",
 "source_mtime": "2026-12-08T14:59:12Z", "data": [...]}
```

- `generated_at` is when the answer was computed. A kept answer keeps its time, except on `/v1/structure`, where it is
  the time of the request.
- `source_mtime` is the newest modification time of the files the read depends on, those of a personal project's stores
  left out; null for `/v1/structure`.
- `project` is null for health, projects and `all=1`.
- `redacted` appears only when the secret scan dropped lines from `data`. Its value is how many.

An error carries the HTTP status and a code:

```json
{"v": "brain-api/v1", "error": {"status": 403, "code": "personal_sphere", "message": "..."}}
```

| Status | Code | When |
|---|---|---|
| 400 | `bad_request` | an unknown parameter, a bad value, a query over 2000 characters, no default project |
| 401 | `unauthorized` | no token, or not the machine's (`WWW-Authenticate: Bearer`) |
| 403 | `forbidden` | a Host or Origin that is not loopback, a `Sec-Fetch-Site` that is neither `same-origin` nor `none` |
| 403 | `personal_sphere` | a project of the personal sphere, on any path but `/v1/structure` (see below) |
| 404 | `not_found` | a path outside the list, an unknown project, an unknown node |
| 404 | `not_here` | `/v1/structure` of a project whose root or one of whose stores is missing on this machine or cannot be read by this account: no partial count is given (`stores: []` is its root's `notes/graph`, when there is one) |
| 405 | `method_not_allowed` | any method but GET and HEAD (`Allow: GET, HEAD`) |
| 413 | `payload_too_large` | a request body over 1 MB |
| 500 | `read_failed`, `internal_error` | a store that does not load (`brain check` says why), a read that broke (the log says why) |

An edge whose end is in no store (a merge that lost a node) does not stop a read: it is left out of the answer, and the
server's log says how many, with the first ones, at each load of the graph. `brain item show` and `brain items` do the
same, on stderr. `brain check` still refuses the store.

A reader treats an unknown code by its status.

### The contract

`brain-api/v1` is a public contract of the engine (`schemas/brain-api.schema.json`, the contract `brain-api` in
`contracts.lock/`; [formats.md](formats.md), « Out: the read API »):

- A reader ignores a key it does not know.
- A path, a parameter or a key added is additive and stays v1.
- A key removed or renamed, or a path whose meaning changes, is `brain-api/v2`, served beside v1 for a transition.
- `data` follows each command's own `--json` contract: `/v1/queue` carries `brain queue --json` v1. A read the CLI has
  no `--json` for gets one in the CLI first. Three paths have no command and carry the server's own document, whose
  shape is in the schema: `/v1/health`, `/v1/projects` and `/v1/structure`, the last a projection made for the API.

## Security

The threat model has three cases: a page of another site in the owner's browser, a local process of another user,
and a stale page after a token rotation.

- **Loopback only.** The server binds 127.0.0.1, ::1 or localhost and refuses any other address, without reading
  anything first. A reader on another machine belongs to a remote face behind its own authentication, not to this
  server.
- **Host, Origin, Sec-Fetch-Site.** A Host or Origin that names another host is refused with 403 before anything is
  read, which blocks DNS rebinding. `Origin: null` is refused too. A `Sec-Fetch-Site` other than `same-origin` or
  `none` is refused when sent. The server sends no CORS header, so a page of another origin cannot read an answer even
  when the request reaches it. A page reads the API through its own server (the hub page's bridge relays an allowlist
  of `/v1/` paths), which keeps the token server side.
- **The machine's token** (`brain.ipcauth`, docs/mcp.md « The machine's token ») is required on every path but
  `/v1/health`, as `Authorization: Bearer`, compared in constant time. The file is read on each request, so a rotation
  revokes the old token at once and a deleted token refuses everything. The server refuses to start without it.
- **Read only.** GET and HEAD only. The answers carry `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
- **Bounded.** A request body is at most 1 MB, a query at most 2000 characters with 64 fields, a body sent in chunks
  is refused (400), and a connection silent for 30 s is closed.
- **Secret scan.** Every answer passes `brain.secretscan`: a line with a key's shape is dropped and counted in
  `redacted`. No secret is an endpoint: the vault, the keystore and config.json's secrets are not served.
- **The personal sphere.** A project under the scope tree's sphere `personal` (the engine's default sphere id), with a
  class floor of confidential or stricter, or whose place in the scope tree is unknown, is answered by its structure
  only (`wi-brain-api-personal-structure`): `/v1/structure?project=<id>` gives counts under fixed keys, with no title,
  text, id or file time. Neither a failure nor the server's log quotes the store there (the log counts the lines it
  leaves out), and its graph is not kept in memory, only its counts. Every other path refuses it (403
  `personal_sphere`), `/v1/projects` shows its id and `personal: true` only, and `all=1` leaves it out. Its nodes also reach another project's graph as foreign nodes, through a cross-store edge: every
  answer drops a row, an edge or a value that names one, and `/v1/items/<id>` answers 404 for one.
  `tests/test_readapi.py` checks that no id or title of such a project's content reaches any answer.

`brain health ipc` probes the default port: something answering there must refuse a GET without the token with 401.
A server started on another port, as the bridge's child may be, is not probed.

## How it stays current

Each project's state is the signature of the files its reads depend on, by size and modification time:

- its stores' YAML, and the registry's other stores (a graph loads the nodes of theirs its edges name);
- the registry, the scope tree and config.json;
- `records/ddr/`;
- `notes/*.md` and its journals;
- `docs/specs/`;
- its last forecast;
- the owner's queue order (`<BRAIN_HOME>/ledger/queue-*.jsonl`).

A request looks at the signature (a directory listing, milliseconds) and serves the kept answer when nothing moved.
A change drops the project's answers and its loaded graphs (`brain.reads.memoized`), and the next read loads the
store once for every filter. A background look every `--watch` seconds remakes the last 32 answers asked of a changed
project before anyone asks again. A new day drops every answer, since the queue's ranks age. A project keeps its last
64 answers (the oldest dropped first), so a search box that asks many does not grow the process.

One read computes at a time, because the graph engine (research_graph) redirects the process's stdout while it runs. A kept
answer is served without waiting.

Measured on the owner's machine under load: the first `/v1/items` takes 6 to 10 s (the graph load), then 0.05 to
0.3 s; `/v1/queue` takes 2 to 3 s cold, then 0.06 to 0.3 s.
