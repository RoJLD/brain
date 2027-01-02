# The brain's read API: `brain serve`

`brain serve` (`brain.readapi`, `wi-brain-api-serve`, spec-brain-frontend §2) keeps the brain loaded in one process and
answers reads on loopback in JSON, under the public contract `brain-api/v1`. A page or an app reads the brain live
through it. Running the `brain` command once per read costs a process start and a full graph load each time: 6 to 42 s
per view on a loaded machine. The server loads each project's graph once and keeps its answers. A kept answer comes
back in tens of milliseconds. A change to the project's files is picked up within `--watch` seconds.

The server is read only: GET and HEAD, no endpoint runs a command, writes a record or answers a question. A read may
refresh what the engine keeps to read faster (`<BRAIN_HOME>/cache`), as any command does. It starts no service. It runs in the foreground of whoever launched it, and an always-on or logon start is the owner's decision.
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
| `/v1/status` | `brain status --quick --json` of the project: no audit, stack, code index or scheduler probe. Its `alerts` are counted by level and source, without their subject or message; `quota` is the last one written on this machine, without `live` and `queue`, which list items of every project | `project` |
| `/v1/next` | `brain next --json`, from the graph and the pinned release. Not read: the merges, the release check and the transcripts (`merged`, `forecast`, `delivered`, `look_at`, `session_asks` are null), the claims when they are on (`claims.error` says so: an item shown startable may be held by another worker), and the births git knows (`ageing.skipped`: an item without `props.created` does not age). `lots.caps` is the moment's: the memory, the working sessions and the quota | `project` |
| `/v1/milestones` | the Milestones tab's three views, the `plan` panel of `brain tui --json`: `trees` (the work by milestone and by wave), `bands` (each row's dates, from the last forecast) and `path` (`brain milestone path --json`) | `project` |
| `/v1/forecast` | the last forecast `brain forecast` saved, without its rows per item, its past bars and its inputs' digests (`left_out` names them); null when none is saved. Never computed here | `project` |
| `/v1/features` | `brain features list --json` | `project`, `status`, `domain`, `repo`, `module`, `value` |
| `/v1/journal` | `brain journal last N --json`, oldest first; the entries left out of the N are counted in `withheld` | `project`, `last` (default 1; 0: all) |
| `/v1/adr/<id>` | `brain adr show --json`, by an ADR's id or by the id of a node it decides | `project` |
| `/v1/specs/<id>` | `brain spec show --json`, by the id of a Spec node alone: a path is never taken, and the document is a Markdown file of the project | `project`, `section`, or `toc=1` for its headings |
| `/v1/cockpit` | `{cockpit, scope, read_at, panels: {queue, alerts, milestones, frontier, sessions}}`: the cockpit's panels as counts and states. The queue is counted by kind and band (`/v1/queue` has its entries), the alerts are those the files tell, by level and source, and a session has its state and numbers (`plan`: `step`, `total`, `done`), never a title, a folder, a branch or a step's words | `project` |

The nine paths from `/v1/status` on (`brain.apireads`, `wi-brain-api-reads`) start no brain command, reach no network and
write no record. The `domain`, `repo` and `module` of `/v1/features` are any text, compared whole. Git is run read only, on this machine: what the pinned release holds, and the checkout a session's
folder belongs to.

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
- `withheld` appears only when a path from `/v1/status` on left out entries or texts, for the personal sphere or their
  class (see « Security »). Its value is how many.
- `unchecked` appears only when this machine cannot read every project of the personal sphere in full. Its value is how
  many it cannot (see « Security »).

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
| 403 | `personal_sphere` | a decision or a spec whose text names a node of the personal sphere; a journal, a decision or a spec whose file is kept back by its class or its place; `/v1/next` of a project whose backlog a project of the sphere holds |
| 404 | `not_found` | a path outside the list, an unknown project, node, decision, spec or section, a project without a journal |
| 404 | `not_here` | `/v1/structure`, or a path from `/v1/status` on, of a project whose root or one of whose stores is missing on this machine or cannot be read by this account: no partial count is given (`stores: []` is its root's `notes/graph`, when there is one) |
| 405 | `method_not_allowed` | any method but GET and HEAD (`Allow: GET, HEAD`) |
| 413 | `payload_too_large` | a request body over 1 MB |
| 500 | `read_failed`, `internal_error` | a store that does not load (`brain check` says why), a journal, a decision or a spec while a project of the personal sphere cannot be read in full, a read that broke (the log gives the error's type and place, never its text) |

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
  no `--json` for gets one in the CLI first. Four paths have no command and carry the server's own document, whose
  shape is in the schema: `/v1/health`, `/v1/projects`, and two projections made for the API, `/v1/structure` and
  `/v1/cockpit`.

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
  answer drops a row, an edge or a value that names one, and `/v1/items/<id>` answers 404 for one. A text that names
  one is left out whole on a path from `/v1/status` on: a journal entry is missing from the list, a decision or a spec
  answers 403, another text is null, and `withheld` counts them. An id is found wherever it stands, in a branch, a slug
  or a URL, percent-encoded or not. Two cases are not one: the word around it is the id of a shared node that only
  starts alike (`wi-a` in `wi-a-b`), and an id of a single word (`health`) inside another word or a shared id.
  To know those names, the server reads the stores of the sphere's projects. When one of them is not on this machine or
  does not parse, `/v1/journal`, `/v1/adr/<id>` and `/v1/specs/<id>` answer 500 `read_failed` for every project until it
  reads again: a machine without that checkout serves no text. The other paths answer, with `unchecked` in the envelope:
  an id that a shared store's edge names and no readable store holds is then taken for one of the sphere's and left out
  like one, but a title may still name a node that no edge does.
  `tests/test_readapi.py` checks that no id or title of such a project's content reaches any answer.
- **The class of a file.** A journal, a decision log or a spec that `config.json` `classes.stores` declares confidential
  or stricter, or that lies under the root of a project of the personal sphere, answers 403, whatever its project's own
  class. A log with one such fragment is kept back whole. A declaration, or a
  `config.json`, that does not parse keeps every one back.

`brain health ipc` probes the default port: something answering there must refuse a GET without the token with 401.
A server started on another port, as the bridge's child may be, is not probed.

## How it stays current

Each project's state is the signature of the files its reads depend on, by size and modification time:

- its stores' YAML, and the registry's other stores (a graph loads the nodes of theirs its edges name);
- the registry, the scope tree and config.json;
- `records/ddr/`;
- `notes/*.md`, its journals and its decision logs, with their fragments' folders;
- `docs/specs/`;
- its last forecast;
- the owner's queue order (`<BRAIN_HOME>/ledger/queue-*.jsonl`).

A request looks at the signature (a directory listing, milliseconds) and serves the kept answer when nothing moved.
A change drops the project's answers and its loaded graphs (`brain.reads.memoized`), and the next read loads the
store once for every filter. A background look every `--watch` seconds remakes the last 32 answers asked of a changed
project before anyone asks again. A new day drops every answer, since the queue's ranks age. A project keeps its last
64 answers (the oldest dropped first), so a search box that asks many does not grow the process.

Some reads also depend on what the watch does not look at, so their answer is kept a while only: `/v1/status` 60 s (the
ledgers, the alert events), `/v1/cockpit` 10 s (the transcripts), `/v1/next` 30 s (the engine's clone, for the pinned
release, and for `lots.caps` the memory, the working sessions and the quota), `/v1/milestones` 300 s (the engine's
clone). `/v1/specs/<id>` reads its document at each request and is never kept.

One read computes at a time, because the graph engine (research_graph) redirects the process's stdout while it runs. A kept
answer is served without waiting.

Measured on the owner's machine under load: the first `/v1/items` takes 6 to 10 s (the graph load), then 0.05 to
0.3 s; `/v1/queue` takes 2 to 3 s cold, then 0.06 to 0.3 s.
