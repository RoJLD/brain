"""brain.readapi, ``brain serve``: the brain's resident read API on loopback, brain-api/v1 (wi-brain-api-serve,
spec-brain-frontend §2): its answers are the commands' own --json documents in an envelope, its checks refuse a
foreign Host, Origin or Sec-Fetch-Site, a missing token and any method but GET and HEAD, the personal sphere is
answered in counts only and never leaks, and each project's graph is loaded once and read again when its files change."""

import genericpath
import http.client
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest
from brain import apireads, cli, contracts, graph, ipcauth, ipchealth, msg, readapi, reads, schema, scopes

FIXTURES = Path(__file__).parent / "fixtures" / "formats" / "brain-api" / "v1"
SECRET = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"   # a key's shape, never a real one
LIFE_ITEM = "wi-life-secret-plan"
LIFE_TITLE = "Plan the private trip"
NEW = [p.replace("{id}", "spec-x" if "specs" in p else "wi-one") for p in apireads.READS]   # brain.apireads' paths


@pytest.fixture
def brain(tmp_path, monkeypatch, store):
    """A registry of three projects: alpha (the server's own, the store fixture's root), life (under the scope tree's
    sphere personal) and vault (a class floor of confidential), each with a store."""
    root = store.parent.parent
    for name, nid, title in (("life", LIFE_ITEM, LIFE_TITLE), ("vault", "wi-vault-key", "Rotate the vault key")):
        s = tmp_path / name / "notes" / "graph"   # ids unique across the registry, as brain check holds them
        shutil.copytree(store, s)
        for f in (s / "nodes" / "_generated_decisions.yaml", s / "edges" / "work.yaml"):
            f.write_text("", encoding="utf-8")
        (s / "nodes" / "work.yaml").write_text(f"- {{id: {nid}, type: WorkItem, status: todo, title: \"{title}\"}}\n",
                                               encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    (root / "projects.yaml").write_text(
        "alpha: {root: ., title: The alpha project}\n"
        f"life: {{root: ../life, title: \"{LIFE_TITLE} and more\", parent: personal}}\n"
        "vault: {root: ../vault, title: The vault, classes: {floor: confidential}}\n", encoding="utf-8")
    (root / "scopes.yaml").write_text("v: 1\nscopes:\n  personal: {type: sphere, title: Personal}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.delenv("BRAIN_SCOPES", raising=False)
    monkeypatch.setattr(graph, "research_graph_json", lambda *a: None)   # research_graph pending: not this test's
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def httpd(brain):
    ipcauth.init()
    httpd = readapi.make(brain, "127.0.0.1", 0)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def _get(httpd, path, headers=None, method="GET", body=None):
    """(status, the parsed body or None, headers) of one request, with the machine's token unless told otherwise."""
    conn = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=60)
    h = {"Authorization": f"Bearer {ipcauth.read()}", **(headers or {})}
    conn.request(method, path, body=body, headers={k: v for k, v in h.items() if v is not None})
    r = conn.getresponse()
    raw = r.read()
    out = r.status, (json.loads(raw) if raw else None), {k.lower(): v for k, v in r.getheaders()}
    conn.close()
    return out


def _valid(doc):
    assert schema.validate("brain-api", doc, schema.STRICT) == ([], []), doc


# --- the answers: the commands' own documents in the envelope ---------------------------------------------------------

def test_items_are_brain_items_rows_in_the_envelope(httpd, brain, store):
    status, doc, headers = _get(httpd, "/v1/items")
    assert status == 200 and headers["content-type"].startswith("application/json")
    _valid(doc)
    assert doc["v"] == "brain-api/v1" and doc["project"] == "alpha"
    assert doc["source_mtime"] and doc["generated_at"]
    assert doc["data"] == json.loads(json.dumps(reads.items(brain, store), default=str))   # brain items --json's rows
    assert [r["id"] for r in doc["data"]] == ["wi-two", "wi-one"]   # doing first, as the command
    assert [r["id"] for r in _get(httpd, "/v1/items?priority=P0")[1]["data"]] == ["wi-one"]
    assert [r["id"] for r in _get(httpd, "/v1/items?status=doing&status=todo&limit=1")[1]["data"]] == ["wi-two"]
    assert _get(httpd, "/v1/items?status=done")[1]["data"] == []
    assert [r["id"] for r in _get(httpd, "/v1/items?prop=idea=Ada")[1]["data"]] == ["wi-one"]
    assert [r["id"] for r in _get(httpd, "/v1/items?text=second&all=1")[1]["data"]] == ["wi-two"]
    assert _get(httpd, "/v1/items?project=alpha")[1]["project"] == "alpha"


def test_one_item_is_item_show_without_its_history(httpd, brain, store):
    status, doc, _ = _get(httpd, "/v1/items/wi-one")
    assert status == 200 and doc["project"] == "alpha"
    _valid(doc)
    assert doc["data"]["history"] is None
    detail, _ = reads.item(brain, [store], "wi-one", git=False)
    assert doc["data"]["decisions"] == json.loads(json.dumps(detail["decisions"], default=str))
    status, doc, _ = _get(httpd, "/v1/items/wi-nope")
    assert status == 404 and doc["error"]["code"] == "not_found"
    _valid(doc)


@pytest.mark.parametrize("nid", ["doc:alpha:docs/guide.md", "doc:alpha:docs/guide.md::a-part", "test:alpha:tests/test_x.py",
                                 "workflow:alpha:.github/workflows/ci.yml", "cfg:alpha:guards.shell%3Acommit",
                                 "h2-sweep=iorb"])
def test_an_id_with_a_slash_is_answered_percent_encoded(httpd, store, nid):
    """wi-brain-api-item-slash-ids: the ids of the documents, the tests and the workflows, as brain item show."""
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write(f'\n- {{id: "{nid}", type: WorkItem, status: todo, title: Deep}}\n')
    status, doc, _ = _get(httpd, "/v1/items/" + quote(nid, safe=""))
    assert status == 200 and doc["data"]["id"] == nid and doc["data"]["title"] == "Deep"
    _valid(doc)


@pytest.mark.parametrize("path", [
    "doc:alpha:docs/guide.md",                        # a raw slash: another path, not this endpoint's id
    "..%2F..%2Fconfig.json", "doc%2F..%2F..%2Fconfig.json", "doc:alpha:..%2Fsecret.md", "doc:alpha:a%2F.%2Fb",
    "doc%2F%2Fx", "%2Fetc%2Fpasswd", "doc%2F", "doc%2F..", "a%5C..%5Cb", "wi-a%0A", "wi-a%00", "a%20b",
    "%252E%252E%252Fx", ""])
def test_a_path_that_climbs_or_is_no_id_is_still_a_404(httpd, path):
    status, doc, _ = _get(httpd, "/v1/items/" + path)
    assert status == 404 and doc["error"]["message"].startswith("no such endpoint")


def test_a_doubly_encoded_climb_is_only_an_unknown_id(httpd):
    status, doc, _ = _get(httpd, "/v1/items/doc%252F..%252Fx")
    assert status == 404 and "no such node" in doc["error"]["message"]


def test_a_personal_node_with_a_slash_stays_hidden(httpd, brain, store):
    nid = "doc:life:notes/plan.md"
    with (brain.parent / "life" / "notes" / "graph" / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write(f'- {{id: "{nid}", type: WorkItem, status: todo, title: "{LIFE_TITLE}"}}\n')
    with (store / "edges" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write(f'\n- {{from: wi-alpha-a, to: "{nid}", type: depends_on}}\n')
    status, doc, _ = _get(httpd, "/v1/items/" + quote(nid, safe=""))
    assert status == 404 and "life" not in json.dumps(doc)


def test_the_queue_and_the_pending_decisions_are_their_commands_documents(httpd):
    status, doc, _ = _get(httpd, "/v1/queue")
    assert status == 200 and doc["project"] == "alpha"
    assert schema.validate("queue", doc["data"], schema.STRICT) == ([], [])   # brain queue --json v1
    assert doc["data"]["project"] == "alpha"
    status, doc, _ = _get(httpd, "/v1/decisions/pending")
    assert status == 200 and doc["data"]["project"] == "alpha" and "pending" in doc["data"]


def test_health_needs_no_token_and_says_whether_a_graph_is_loaded(httpd):
    status, doc, _ = _get(httpd, "/v1/health", {"Authorization": None})
    assert status == 200 and doc["project"] is None and doc["source_mtime"] is None
    assert doc["data"]["api"] == "brain-api/v1" and doc["data"]["graph_loaded"] is False
    _get(httpd, "/v1/items")
    assert _get(httpd, "/v1/health")[1]["data"]["graph_loaded"] is True
    head = _get(httpd, "/v1/health", method="HEAD")
    assert head[0] == 200 and head[1] is None and int(head[2]["content-length"]) > 0


# --- the checks -------------------------------------------------------------------------------------------------------

def test_the_token_is_required_everywhere_but_health(httpd):
    paths = [p.replace("{id}", "wi-one") for p in readapi.PATHS if p != "/v1/health"]
    assert "/v1/structure" in paths and len(paths) == len(readapi.PATHS) - 1
    for path in [*paths, "/v1/structure?project=life"]:
        status, doc, headers = _get(httpd, path, {"Authorization": None})
        assert status == 401 and doc["error"]["code"] == "unauthorized" and "data" not in doc, path
        assert headers["www-authenticate"].startswith("Bearer")
    assert _get(httpd, "/v1/items", {"Authorization": "Bearer " + "x" * 43})[0] == 401
    assert _get(httpd, "/v1/items", {"Authorization": f"Basic {ipcauth.read()}"})[0] == 401


def test_a_foreign_host_origin_or_site_is_refused_before_anything_is_read(httpd, monkeypatch):
    monkeypatch.setattr(readapi.Reader, "answer", lambda *a: pytest.fail("read for a refused request"))
    for headers in ({"Host": "evil.example:8792"}, {"Origin": "http://evil.example"}, {"Origin": "null"},
                    {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}):
        status, doc, _ = _get(httpd, "/v1/health", headers)
        assert status == 403 and doc["error"]["code"] == "forbidden", headers


def test_a_loopback_origin_and_a_same_origin_fetch_are_served(httpd):
    for headers in ({"Origin": "http://localhost:3000"}, {"Origin": "http://127.0.0.1:5173"},
                    {"Sec-Fetch-Site": "same-origin"}, {"Sec-Fetch-Site": "none"}, {"Host": "localhost:1"}):
        assert _get(httpd, "/v1/items", headers)[0] == 200, headers


def test_read_only_no_cors_and_a_strict_query(httpd):
    for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
        status, doc, headers = _get(httpd, "/v1/items", method=method, body=b"{}" if method != "OPTIONS" else None)
        assert status == 405 and headers["allow"] == "GET, HEAD" and doc["error"]["code"] == "method_not_allowed"
        assert not any(k.startswith("access-control-") for k in headers), method
    status, _, headers = _get(httpd, "/v1/items", {"Origin": "http://localhost:3000"})
    assert status == 200 and not any(k.startswith("access-control-") for k in headers)
    assert headers["cache-control"] == "no-store" and headers["x-content-type-options"] == "nosniff"
    for path in ("/v1/other", "/v2/items", "/v1/items/a%2Fb", "/v1/items/a/b", "/v1/items/..", "/mcp"):
        assert _get(httpd, path)[0] == 404, path
    for path in ("/v1/items?foo=1", "/v1/items?text=a&text=b", "/v1/items?status=nope", "/v1/items?all=maybe",
                 "/v1/items?limit=-1", "/v1/queue?status=todo", "/v1/items?project=../x", "/v1/items?prop=a%20b",
                 "/v1/items?wave=", "/v1/items?status=", "/v1/items?" + "x" * (readapi.MAX_QUERY + 1)):
        status, doc, _ = _get(httpd, path)
        assert status == 400 and doc["error"]["code"] == "bad_request", path
    assert _get(httpd, "/v1/items?project=nowhere")[0] == 404
    with socket.create_connection(("127.0.0.1", httpd.server_address[1]), timeout=30) as sock:   # said, not sent
        sock.sendall(f"GET /v1/items HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {ipcauth.read()}\r\n"
                     f"Content-Length: {readapi.MAX_BODY + 1}\r\n\r\n".encode())
        assert sock.recv(100).startswith(b"HTTP/1.1 413 ")


def test_it_binds_loopback_only_and_never_without_a_token(brain):
    with pytest.raises(ipcauth.TokenError, match="brain ipc token --init"):
        readapi.make(brain, "127.0.0.1", 0)
    ipcauth.init()
    for host in ("0.0.0.0", "192.168.1.10", "::", "example.com"):
        with pytest.raises(ValueError, match="loopback address only"):
            readapi.make(brain, host, 0)
    assert cli.main(["serve", "--host", "0.0.0.0"]) == 2


def test_a_rotated_token_revokes_the_old_one_without_a_restart(httpd):
    old = ipcauth.read()
    ipcauth.token_file().unlink()
    assert _get(httpd, "/v1/items", {"Authorization": f"Bearer {old}"})[0] == 401
    ipcauth.init()
    assert ipcauth.read() != old
    assert _get(httpd, "/v1/items", {"Authorization": f"Bearer {old}"})[0] == 401
    assert _get(httpd, "/v1/items")[0] == 200


def test_every_answer_passes_the_secret_scan(httpd, store):
    with open(store / "nodes" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write(f"- {{id: wi-leak, type: WorkItem, status: todo, title: \"Leak\", props: {{note: \"{SECRET}\"}}}}\n")
    status, doc, _ = _get(httpd, "/v1/items/wi-leak")   # item show carries the props
    assert status == 200 and SECRET not in json.dumps(doc) and doc["redacted"] >= 1
    assert doc["data"]["id"] == "wi-leak"
    _valid(doc)


# --- the personal sphere (FE-3: its structure only) -------------------------------------------------------------------

def test_a_project_of_the_personal_sphere_or_a_confidential_floor_is_refused(httpd):
    for project in ("life", "vault"):
        for path in ("/v1/items", "/v1/items/wi-one", "/v1/queue", "/v1/decisions/pending", *NEW):
            status, doc, _ = _get(httpd, f"{path}?project={project}")
            assert status == 403 and doc["error"]["code"] == "personal_sphere", (project, path)
            _valid(doc)


def test_nothing_of_the_personal_sphere_crosses_the_api(httpd):
    """FE-3: no title, text or id of a personal project's content in any answer, the lists of every project included;
    the registry shows the project's id and its mark only."""
    bodies = []
    for path in ("/v1/health", "/v1/projects", "/v1/items", "/v1/items?all=1", "/v1/queue", "/v1/queue?all=1",
                 "/v1/decisions/pending", "/v1/decisions/pending?all=1", "/v1/items?project=life",
                 f"/v1/items/{LIFE_ITEM}?project=life", f"/v1/items/{LIFE_ITEM}", "/v1/structure?project=life"):
        status, doc, _ = _get(httpd, path)
        bodies.append(json.dumps(doc))
    text = "\n".join(bodies)
    assert LIFE_ITEM not in text and LIFE_TITLE not in text and "life/notes" not in text.replace("\\\\", "/")
    projects = {p["id"]: p for p in _get(httpd, "/v1/projects")[1]["data"]["projects"]}
    assert projects["life"] == {"id": "life", "personal": True}
    assert projects["vault"] == {"id": "vault", "personal": True}
    assert projects["alpha"] == {"id": "alpha", "title": "The alpha project", "personal": False}
    queue_all = _get(httpd, "/v1/queue?all=1")[1]
    assert queue_all["project"] is None and [d["project"] for d in queue_all["data"]] == ["alpha"]
    assert [d["project"] for d in _get(httpd, "/v1/decisions/pending?all=1")[1]["data"]] == ["alpha"]


LIFE_NODES = f"""
- {{id: {LIFE_ITEM}, type: WorkItem, status: todo, title: "{LIFE_TITLE}"}}
- {{id: wi-life-b, type: WorkItem, status: todo, title: "Call the doctor"}}
- {{id: wi-life-c, type: WorkItem, status: done, title: "Sell the car"}}
- {{id: wi-life-d, type: WorkItem, status: wedding, title: "Book the hall"}}
- {{id: ms-life-a, type: Milestone, status: reached, title: "Moved house"}}
- {{id: ms-life-b, type: Milestone, status: pending, title: "Retired"}}
"""


@pytest.fixture
def life(brain, monkeypatch):
    """The personal project with items, milestones and a status of its own, and one question that waits."""
    store = brain.parent / "life" / "notes" / "graph"
    (store / "nodes" / "work.yaml").write_text(LIFE_NODES, encoding="utf-8")
    f = store / "schema.yaml"   # a status of its own
    f.write_text(f.read_text(encoding="utf-8").replace("statuses: [", "statuses: [wedding, ")
                 .replace("WorkItem: [", "WorkItem: [wedding, "), encoding="utf-8")
    pending = {"open_questions": [{"id": "wi-life-b", "question": "Which doctor?"}]}
    monkeypatch.setattr(graph, "research_graph_json", lambda *a: dict(pending))
    return store


def _numbers(doc):
    """Every leaf of a structure is a count, or None."""
    leaves = [v for part in doc.values() for v in part.values()]
    return all(v is None or type(v) is int for v in leaves)


def test_a_personal_project_is_answered_in_counts_only(life, httpd):
    status, doc, _ = _get(httpd, "/v1/structure?project=life")
    _valid(doc)
    assert status == 200 and doc["project"] == "life" and doc["source_mtime"] is None
    assert doc["data"] == {"items": {"todo": 2, "doing": 0, "blocked": 0, "done": 1, "dropped": 0, "other": 1},
                           "milestones": {"total": 2, "reached": 1}, "decisions": {"waiting": 1}}
    shape = schema.load("brain-api")["$defs"]["structure"]["properties"]
    assert set(doc["data"]) == set(shape) and set(doc["data"]["items"]) == set(shape["items"]["required"])
    text = json.dumps(doc)
    assert not [w for w in ("wi-", "ms-", "wedding", "doctor", "car", "hall", "house", LIFE_TITLE) if w in text]


def test_a_project_outside_the_sphere_has_a_structure_too(httpd):
    status, doc, _ = _get(httpd, "/v1/structure")
    _valid(doc)
    assert status == 200 and doc["project"] == "alpha" and _numbers(doc["data"])
    rows = _get(httpd, "/v1/items?all=1")[1]["data"]
    assert sum(doc["data"]["items"].values()) == len(rows) > 0
    assert doc["data"]["decisions"]["waiting"] is None   # the store's pending list did not run: not a zero


def test_a_structure_that_cannot_be_read_never_quotes_the_store(life, httpd):
    (life / "nodes" / "work.yaml").write_text(
        f"- {{id: {LIFE_ITEM}, type: WorkItem, status: nowhere, title: \"{LIFE_TITLE}\"}}\n", encoding="utf-8")
    status, doc, _ = _get(httpd, "/v1/structure?project=life")
    assert status == 500 and doc["error"]["code"] == "read_failed"
    assert LIFE_ITEM not in json.dumps(doc) and "nowhere" not in json.dumps(doc) and "graph" not in json.dumps(doc)


def test_the_watch_keeps_a_personal_projects_counts_and_nothing_else(life, httpd, brain):
    """A project moved into the sphere while it is served: its rows and its graph leave the server's memory, its counts
    stay live."""
    _get(httpd, "/v1/items")
    _get(httpd, "/v1/structure")
    _get(httpd, "/v1/queue?all=1")
    _get(httpd, "/v1/decisions/pending?all=1")
    httpd.reader.watch_once()
    assert len(httpd.reader.cache["*"].answers) == 2
    f = brain / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("{root: .,", "{root: ., parent: personal,"), encoding="utf-8")
    httpd.reader.watch_once()
    assert "*" not in httpd.reader.cache   # its rows were in the answers of every project too
    cached = httpd.reader.cache["alpha"]
    assert {k[0] for k in [*cached.answers, *cached.hot]} == {readapi.STRUCTURE} and cached.memo == {}
    assert _get(httpd, "/v1/items")[0] == 403 and _get(httpd, "/v1/structure")[0] == 200
    before = _get(httpd, "/v1/structure?project=life")[1]["data"]["items"]["todo"]
    with open(life / "nodes" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write("- {id: wi-life-e, type: WorkItem, status: todo, title: Another}\n")
    assert httpd.reader.watch_once() >= 1
    assert _get(httpd, "/v1/structure?project=life")[1]["data"]["items"]["todo"] == before + 1
    assert all(httpd.reader.cache[n].memo == {} for n in ("alpha", "life"))


@pytest.mark.parametrize("missing", ["root", "the store", "one store of two"])
def test_a_structure_is_never_counted_from_a_part(life, httpd, brain, missing):
    """A root or a store that is not on this machine: no zero, no partial count, and no path in the answer."""
    if missing == "one store of two":
        f = brain / "projects.yaml"
        f.write_text(f.read_text(encoding="utf-8").replace("{root: ../life,", "{root: ../life, stores: [notes/graph, "
                                                           "notes/other],"), encoding="utf-8")
    else:
        shutil.rmtree(life if missing == "the store" else brain.parent / "life")
    status, doc, _ = _get(httpd, "/v1/structure?project=life")
    _valid(doc)
    assert status == 404 and doc["error"]["code"] == "not_here" and "data" not in doc
    assert not [w for w in ("notes", "other", str(brain.parent)) if w in doc["error"]["message"]]


def _no_store_declared(brain):
    f = brain / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("{root: ../life,", "{root: ../life, stores: [],"),
                 encoding="utf-8")


def test_stores_none_reads_the_roots_own_graph(life, httpd, brain):
    """``stores: []`` is the root's notes/graph, as for the rest of the engine: counted, watched, and zeros only when
    there is none."""
    _no_store_declared(brain)
    data = _get(httpd, "/v1/structure?project=life")[1]["data"]
    assert data["items"]["todo"] == 2 and data["milestones"]["total"] == 2 and data["decisions"]["waiting"] == 1
    with open(life / "nodes" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write("- {id: wi-life-e, type: WorkItem, status: todo, title: Another}\n")
    assert _get(httpd, "/v1/structure?project=life")[1]["data"]["items"]["todo"] == 3
    shutil.rmtree(life)
    status, doc, _ = _get(httpd, "/v1/structure?project=life")
    assert status == 200 and not any(doc["data"]["items"].values()) and doc["data"]["decisions"]["waiting"] == 0


def test_a_personal_project_with_no_store_declared_crosses_no_more(life, httpd, brain, store):
    _no_store_declared(brain)
    _link(store, "wi-one", LIFE_ITEM)
    for path in ("/v1/items", "/v1/items?all=1", "/v1/items/wi-one", "/v1/queue", "/v1/decisions/pending?all=1"):
        body = json.dumps(_get(httpd, path)[1])
        assert LIFE_ITEM not in body and LIFE_TITLE not in body, path
    before = _get(httpd, "/v1/items")[1]["source_mtime"]
    os.utime(life / "nodes" / "work.yaml", (4_000_000_000, 4_000_000_000))
    assert _get(httpd, "/v1/items")[1]["source_mtime"] == before


def _deny(monkeypatch, folder):
    """This account cannot look at what ``folder`` holds (on Windows, 3.12 and later ask the system, not os.stat)."""
    real, denied = os.stat, str(folder) + os.sep

    def stat(path, *a, **k):
        if isinstance(path, (str, os.PathLike)) and str(path).startswith(denied):
            raise PermissionError(13, "denied", str(path))
        return real(path, *a, **k)
    monkeypatch.setattr(os, "stat", stat)
    monkeypatch.setattr(os.path, "isfile", genericpath.isfile)
    monkeypatch.setattr(os.path, "isdir", genericpath.isdir)


@pytest.mark.parametrize("declared", [True, False])
def test_a_root_this_account_cannot_look_at_stops_no_other_project(life, httpd, brain, monkeypatch, capfd, declared):
    if not declared:
        _no_store_declared(brain)
    _deny(monkeypatch, brain.parent / "life")
    assert _get(httpd, "/v1/items")[0] == 200 and _get(httpd, "/v1/queue")[0] == 200
    status, doc, _ = _get(httpd, "/v1/structure?project=life")
    assert status == 404 and doc["error"]["code"] == "not_here"
    hidden = str(brain.parent / "life") + os.sep
    assert hidden not in json.dumps(doc) and hidden not in capfd.readouterr().err


def test_the_items_of_a_store_that_cannot_be_read_are_not_left_out_in_silence(httpd, brain, store, monkeypatch, capfd):
    other = store.parent / "other"
    shutil.copytree(store, other)
    f = brain / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("{root: .,", "{root: ., stores: [notes/graph, notes/other],"),
                 encoding="utf-8")
    _deny(monkeypatch, other)
    for path in ("/v1/items", "/v1/items/wi-one"):
        status, doc, _ = _get(httpd, path)
        assert status == 500 and doc["error"]["code"] == "read_failed" and "other" not in json.dumps(doc), path
    assert str(other) not in capfd.readouterr().err


def test_a_kept_answer_that_names_its_project_reads_the_registry_once(httpd, monkeypatch):
    from brain import projects
    _get(httpd, "/v1/items")
    reads_of, real = [], projects.load
    monkeypatch.setattr(projects, "load", lambda *a, **k: reads_of.append(a) or real(*a, **k))
    assert _get(httpd, "/v1/items?project=alpha")[0] == 200
    assert len(reads_of) == 1


def test_a_structure_tells_no_time_of_a_change(life, httpd, monkeypatch):
    """An edit that changes no count leaves the answer as it was: generated_at is the request's time, kept or not."""
    now = iter(["2026-01-01T00:00:01Z", "2026-01-01T00:00:02Z", "2026-01-01T00:00:03Z"])
    real = readapi.iso
    monkeypatch.setattr(readapi, "iso", lambda ts=None: next(now) if ts is None else real(ts))
    first, kept = (_get(httpd, "/v1/structure?project=life")[1] for _ in range(2))
    f = life / "nodes" / "work.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("Retired", "Retired early"), encoding="utf-8")
    _touch(f)
    after = _get(httpd, "/v1/structure?project=life")[1]
    assert [d.pop("generated_at")[-3:] for d in (first, kept, after)] == ["01Z", "02Z", "03Z"]
    assert first == kept == after
    assert all(b"2026" not in body for _, body, _ in httpd.reader.cache["life"].answers.values())


@pytest.mark.parametrize("broken", [False, True])
def test_the_log_of_a_structure_names_nothing_of_the_store(life, httpd, capfd, monkeypatch, broken):
    """A read's notes (an edge left out, a list that failed) name the store and its nodes: the log counts them."""
    _link(life, LIFE_ITEM, "wi-life-gone")
    monkeypatch.setattr(graph, "research_graph_json",
                        lambda root, store, *a: print(f"brain: failed: {LIFE_TITLE}", file=sys.stderr))
    if broken:
        (life / "nodes" / "work.yaml").write_text(
            f"- {{id: {LIFE_ITEM}, type: WorkItem, status: nowhere, title: \"{LIFE_TITLE}\"}}\n", encoding="utf-8")
    capfd.readouterr()
    assert _get(httpd, "/v1/structure?project=life")[0] == (500 if broken else 200)
    log = capfd.readouterr().err
    assert "/v1/structure of life" in log and (broken or "2 line(s) unsaid" in log)
    assert not [w for w in (LIFE_TITLE, "wi-life", "nowhere", "notes", str(life)) if w in log]


def test_a_personal_store_s_time_is_not_another_project_s(life, httpd):
    before = _get(httpd, "/v1/items")[1]["source_mtime"]
    f = life / "nodes" / "work.yaml"
    os.utime(f, (4_000_000_000, 4_000_000_000))
    assert _get(httpd, "/v1/items")[1]["source_mtime"] == before


def _to_owner(root, *headers) -> None:
    f = msg.inbox_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"at": "2026-12-10T09:00:00Z", "from": {"seat": "box2/claude-code/main", "agent": "claude"},
             "to": [{"kind": "owner"}], "kind": "question", "state": "open", "signature": "verified",
             "id": f"20261210T09000000{i}Z-box2-a1b2c3", **h} for i, h in enumerate(headers)]
    f.write_text(json.dumps({"v": 1, "stores": {"k": {"root": str(root), "machine": "box1", "sync": True,
                                                      "at": "2026-12-10T09:00:00Z", "messages": rows}}}), encoding="utf-8")


def test_a_message_that_names_a_personal_item_is_left_out_whole(httpd, brain):
    """T41: a message filed under a served project that names a personal item, by its item, its thread or its subject,
    is not in the queue served, its subject neither; the owner's own terminal still lists it."""
    _to_owner(brain, {"subject": "Which date for the private trip?", "item": LIFE_ITEM},
              {"subject": "The trip again", "thread": LIFE_ITEM},
              {"subject": f"Look at {LIFE_ITEM}, please"},
              {"subject": "A named project", "item": LIFE_ITEM, "project": "alpha"},
              {"subject": "Which runner for the CI?", "item": "wi-one"})
    for path in ("/v1/queue", "/v1/queue?all=1"):
        status, doc, _ = _get(httpd, path)
        text = json.dumps(doc)
        assert status == 200 and "Which runner for the CI?" in text
        assert not [w for w in (LIFE_ITEM, "private trip", "trip again", "named project") if w in text]
    from brain import projects, queue
    own = queue.build(projects.for_root(brain), transcripts=False)
    assert len([e for e in own["entries"] if e["source"] == "message"]) == 5


@pytest.mark.parametrize("floor", ["Confidential", "confidentiel", "top", "''", "[confidential]", ""])
def test_a_floor_that_is_no_class_is_taken_for_confidential(httpd, brain, floor):
    f = brain / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("{floor: confidential}", f"{{floor: {floor}}}"), encoding="utf-8")
    status, doc, _ = _get(httpd, "/v1/items?project=vault")
    assert status == 403 and doc["error"]["code"] == "personal_sphere"
    assert "Rotate the vault key" not in json.dumps(_get(httpd, "/v1/items?all=1")[1])


# --- the resident graph -----------------------------------------------------------------------------------------------

def test_the_graph_is_loaded_once_and_an_answer_kept_until_a_file_changes(httpd, store, monkeypatch):
    from research_graph import loader
    loads = []
    real = loader.load_store
    monkeypatch.setattr(loader, "load_store", lambda *a, **k: loads.append(a[0]) or real(*a, **k))
    first = _get(httpd, "/v1/items")[1]
    assert _get(httpd, "/v1/items?priority=P0")[0] == 200 and _get(httpd, "/v1/items/wi-one")[0] == 200
    assert len(loads) == 1                                           # three reads, one load of the store
    again = _get(httpd, "/v1/items")[1]
    assert again == first and len(loads) == 1                       # a kept answer: the same, not recomputed
    work = store / "nodes" / "work.yaml"
    with open(work, "a", encoding="utf-8") as fh:
        fh.write("- {id: wi-three, type: WorkItem, status: todo, title: \"Third\"}\n")
    st = work.stat()
    os.utime(work, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
    after = _get(httpd, "/v1/items")[1]
    assert [r["id"] for r in after["data"]] == ["wi-two", "wi-one", "wi-three"] and len(loads) == 2
    assert after["source_mtime"] >= first["source_mtime"]


def test_the_watch_makes_the_last_answers_again_after_a_change(httpd, store):
    _get(httpd, "/v1/items")
    reader = httpd.reader
    assert reader.watch_once() == 0                                  # nothing changed
    work = store / "nodes" / "work.yaml"
    with open(work, "a", encoding="utf-8") as fh:
        fh.write("- {id: wi-four, type: WorkItem, status: todo, title: \"Four\"}\n")
    st = work.stat()
    os.utime(work, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
    assert reader.watch_once() == 1
    key = next(iter(reader.cache["alpha"].answers))
    assert b"wi-four" in reader.cache["alpha"].answers[key][1]       # made before anyone asked


def _touch(f: Path) -> None:
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))


def _link(store: Path, src: str, dst: str) -> None:
    with open(store / "edges" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write(f"- {{from: {src}, to: {dst}, type: depends_on}}\n")
    _touch(store / "edges" / "work.yaml")


def test_a_personal_node_named_by_another_store_s_edge_never_crosses(httpd, store):
    """A cross-store edge loads the personal store's node as a foreign node of this graph: it is left out of the rows,
    the item's edges, the queue and the lists, and is no item of this project (FE-3)."""
    _link(store, "wi-one", LIFE_ITEM)
    bodies = [json.dumps(_get(httpd, path)[1]) for path in
              ("/v1/items", "/v1/items?all=1", f"/v1/items?text={LIFE_ITEM}", "/v1/items/wi-one", "/v1/queue",
               "/v1/decisions/pending", "/v1/queue?all=1", "/v1/decisions/pending?all=1", *NEW)]
    assert all(LIFE_ITEM not in b and LIFE_TITLE not in b for b in bodies)
    status, doc, _ = _get(httpd, f"/v1/items/{LIFE_ITEM}")
    assert status == 404 and LIFE_ITEM not in json.dumps(doc)
    assert _get(httpd, "/v1/items/wi-one")[0] == 200


def test_another_store_s_change_or_the_registry_s_drops_the_kept_answers(httpd, brain, store, tmp_path):
    beta = tmp_path / "beta" / "notes" / "graph"
    beta.mkdir(parents=True)
    for f in ("schema.yaml", "edges.yaml"):
        shutil.copy(store / f, beta / f)
    (beta / "nodes").mkdir()
    (beta / "edges").mkdir()
    (beta / "nodes" / "work.yaml").write_text("- {id: wi-beta, type: WorkItem, status: todo, title: \"Beta old\"}\n",
                                              encoding="utf-8")
    reg = brain / "projects.yaml"
    reg.write_text(reg.read_text(encoding="utf-8") + "beta: {root: ../beta}\n", encoding="utf-8")
    _link(store, "wi-one", "wi-beta")
    assert "Beta old" in json.dumps(_get(httpd, "/v1/items/wi-one")[1])
    work = beta / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace("Beta old", "Beta new"), encoding="utf-8")
    _touch(work)
    shown = json.dumps(_get(httpd, "/v1/items/wi-one")[1])
    assert "Beta new" in shown and "Beta old" not in shown            # the foreign node read again


def test_the_kept_answers_are_bounded_and_a_chunked_body_is_refused(httpd, monkeypatch):
    monkeypatch.setattr(readapi, "ANSWERS_MAX", 2)
    for text in ("first", "second", "third"):
        assert _get(httpd, f"/v1/items?text={text}")[0] == 200
    assert [dict(k[2]).get("text") for k in httpd.reader.cache["alpha"].answers] == [("second",), ("third",)]
    with socket.create_connection(("127.0.0.1", httpd.server_address[1]), timeout=30) as sock:
        sock.sendall(f"GET /v1/items HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {ipcauth.read()}\r\n"
                     "Transfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\n\r\n".encode())
        answer = sock.recv(4096)
        assert answer.startswith(b"HTTP/1.1 400 ") and b"Connection: close" in answer


# --- the command, the contract and the health check -------------------------------------------------------------------

def test_serve_names_its_url_on_stdout_and_exits_with_its_parent(brain):
    ipcauth.init()
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    out = io.StringIO()
    t0 = time.monotonic()
    assert readapi.serve(brain, "127.0.0.1", 0, watch_s=0.05, parent=child.pid, out=out) == 0
    assert time.monotonic() - t0 < 30
    line = json.loads(out.getvalue().splitlines()[0])
    assert line["v"] == "brain-api/v1" and line["url"].startswith("http://127.0.0.1:") and line["pid"] == os.getpid()


class _Pipe(io.StringIO):
    """stderr read through a pipe: once its reader has died (dead), every write raises."""
    dead = False

    def write(self, s):
        if self.dead:
            raise OSError(22, "Invalid argument")
        return super().write(s)


def test_serve_exits_with_its_parent_when_its_stderr_pipe_is_gone(brain, monkeypatch):
    # wi-brain-api-serve-parent-watch: the parent read stderr through a pipe and died with it; the watch's own message
    # raised, its thread ended and the server ran on, an orphan. It shuts down first now.
    ipcauth.init()
    parent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    out, err = io.StringIO(), _Pipe()
    monkeypatch.setattr(sys, "stderr", err)
    done = threading.Event()

    def run():
        readapi.serve(brain, "127.0.0.1", 0, watch_s=0.05, parent=parent.pid, out=out)
        done.set()
    threading.Thread(target=run, daemon=True).start()
    t0 = time.monotonic()
    while not out.getvalue() and time.monotonic() - t0 < 30:
        time.sleep(0.05)
    assert out.getvalue(), "brain serve did not start"
    err.dead = True        # the parent dies, and its end of the pipe with it
    parent.kill()
    parent.wait(timeout=10)
    assert done.wait(30), "brain serve kept running after its parent exited, its stderr gone"


def test_the_contract_is_registered_with_its_paths_and_fixtures():
    s = schema.load("brain-api")
    assert tuple(s["$defs"]["paths"]["enum"]) == readapi.PATHS
    assert s["properties"]["v"]["enum"] == [readapi.API] and schema.known_v("brain-api") == 1
    c = {c.id: c for c in contracts.registry()}["brain-api"]
    assert c.kind == "interface" and c.version() == 1 and c.schema == "schemas/brain-api.schema.json"
    said = s["properties"]["error"]["properties"]["code"]["description"]
    assert all(code in said for code in [*readapi.ERROR_CODES.values(), "personal_sphere", "read_failed"])
    for name in ("older.json", "newer.json"):
        doc = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        assert schema.validate("brain-api", doc, schema.READ)[0] == []
    assert schema.validate("brain-api", json.loads((FIXTURES / "older.json").read_text(encoding="utf-8")),
                           schema.STRICT) == ([], [])
    errors, _ = schema.validate("brain-api", {"v": "brain-api/v1", "data": []})   # an envelope lacks its keys
    assert errors and all("missing" in e for e in errors)


def test_brain_health_ipc_probes_the_read_server(httpd):
    port = httpd.server_address[1]
    assert ipchealth.probe_serve(port)[0] == "OK"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    assert ipchealth.probe_serve(free)[0] == "OFF"


# --- the plan, the documents and the cockpit (wi-brain-api-reads) ------------------------------------------------------

@pytest.fixture
def plan(brain, store):
    """Alpha with a spec, a journal as a file and fragments, a decision log, features and a saved forecast."""
    (brain / "docs").mkdir(exist_ok=True)
    (brain / "docs" / "x.md").write_text("# Spec X\n\nWhy.\n\n## 1. Goal\n\nTo fly.\n\n## 2. Scope\n\nSmall.\n",
                                         encoding="utf-8")
    (brain / "notes" / "journal.md").write_text(
        "# Journal\n\n## 2026-10-29 — First\n\n- one\n\n## 2026-10-30 — Second\n\n- two\n", encoding="utf-8")
    (brain / "notes" / "decisions.md").write_text("# Decisions\n\n## 2026-10-30 — X (ADR)\n\nWe fly.\n", encoding="utf-8")
    schema_ = store / "schema.yaml"
    schema_.write_text(schema_.read_text(encoding="utf-8").replace("node_types: [", "node_types: [Feature, ")
                       .replace("statuses: [", "statuses: [have, planned, ", 1), encoding="utf-8")
    (store / "nodes" / "features.yaml").write_text(
        "- {id: feat-wing, type: Feature, status: have, title: Wing, props: {domain: flight, value: high}}\n"
        "- {id: feat-tail, type: Feature, status: planned, title: Tail, props: {domain: flight, value: low}}\n",
        encoding="utf-8")
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {id: wave-1.1.0, type: Milestone, status: pending, title: Wave 1.1.0, props: {kind: wave, "
                "release: 1.1.0}}\n- {id: wi-wave, type: WorkItem, status: todo, title: In the wave, props: {priority: "
                "P2, estimate: 50k, where: src/a.py}}\n")
    (store / "edges" / "plan.yaml").write_text("- {from: wi-wave, to: wave-1.1.0, type: part_of}\n"
                                               "- {from: wi-one, to: ms-x, type: part_of}\n"
                                               "- {from: wi-two, to: adr-2026-10-30-x, type: decided_by}\n",
                                               encoding="utf-8")
    return brain


def _command(capsys, *argv):
    """What ``brain <argv>`` prints, parsed."""
    capsys.readouterr()
    cli.main(list(argv))
    return json.loads(capsys.readouterr().out)


def _still(lots):
    """A wave's lots without the moment's caps, nor the merges (not read by brain serve)."""
    return {k: v for k, v in lots.items() if k not in ("caps", "merged", "slot")}


def _data_valid(name, data):
    """``data`` against the schema's own $defs."""
    whole, errors = schema.load("brain-api"), []
    schema._validate(data, whole["$defs"][name], whole, name, errors, [])
    assert errors == []


def _session(tmp_path, monkeypatch, folder, *todos):
    """A transcript of a session in ``folder`` with a plan, under a temporary CLAUDE_CONFIG_DIR."""
    f = tmp_path / "claude" / "projects" / "w-alpha" / "s-plan.jsonl"
    f.parent.mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    f.write_text("".join(json.dumps(r) + "\n" for r in (
        {"type": "user", "cwd": str(folder), "gitBranch": "claude/x", "message": {"content": "go"}},
        {"type": "assistant", "message": {"model": "claude-opus-5-5", "content": [
            {"type": "tool_use", "id": "toolu_1", "name": "TodoWrite", "input": {"todos": [
                {"content": c, "status": state} for c, state in todos]}}]}})), encoding="utf-8")


@pytest.mark.parametrize("path, argv", [
    ("/v1/features", ["features", "list", "--json"]),
    ("/v1/features?status=have&domain=flight", ["features", "list", "--status", "have", "--domain", "flight", "--json"]),
    ("/v1/journal", ["journal", "last", "--json"]),
    ("/v1/journal?last=0", ["journal", "last", "0", "--json"]),
    ("/v1/adr/adr-2026-10-30-x", ["adr", "show", "adr-2026-10-30-x", "--json"]),
    ("/v1/adr/wi-two", ["adr", "show", "wi-two", "--json"]),
    ("/v1/specs/spec-x", ["spec", "show", "spec-x", "--json"]),
    ("/v1/specs/spec-x?section=1", ["spec", "show", "spec-x", "--section", "1", "--json"]),
    ("/v1/specs/spec-x?toc=1", ["spec", "show", "spec-x", "--toc", "--json"])])
def test_a_document_is_its_commands(plan, httpd, capsys, path, argv):
    status, doc, _ = _get(httpd, path)
    assert status == 200 and doc["data"], doc
    _valid(doc)
    assert doc["data"] == _command(capsys, *argv)


def test_next_is_the_commands_but_for_what_it_says_it_did_not_read(plan, httpd, capsys):
    got, said = _get(httpd, "/v1/next")[1]["data"], _command(capsys, "next", "--json")
    assert set(got) == set(said)
    left = {*apireads.UNREAD, "ageing", "claims", "lots"}
    assert got["current"]["id"] == "wave-1.1.0"
    assert _still(got["lots"]) == _still(said["lots"]) and got["lots"]["rounds"]
    assert {k: v for k, v in got.items() if k not in left} == {k: v for k, v in said.items() if k not in left}
    assert all(got[k] is None for k in apireads.UNREAD) and got["ageing"]["skipped"] == apireads.NOT_READ


def test_next_says_when_claims_are_on_and_not_read(plan, httpd):
    f = plan / "config.json"
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "coordination": {"claims": "on"}}),
                 encoding="utf-8")
    claims = _get(httpd, "/v1/next")[1]["data"]["claims"]
    assert claims["state"] == "unreadable" and claims["error"] == apireads.NOT_READ


def test_status_is_the_quick_status_and_writes_no_quota(plan, httpd, capsys):
    from brain import quota
    got = _get(httpd, "/v1/status")[1]["data"]
    assert not quota.status_file().exists()
    said = _command(capsys, "status", "--quick", "--json")
    assert set(got) == set(said)
    assert [{**p, "alerts": None} for p in got["projects"]] == [{**p, "alerts": None} for p in said["projects"]]
    assert got["projects"][0]["alerts"]["open"] == said["projects"][0]["alerts"]["open"]


def test_the_milestones_are_the_path_and_the_tree(plan, httpd, capsys):
    status, doc, _ = _get(httpd, "/v1/milestones")
    assert status == 200
    _data_valid("milestones", doc["data"])
    assert doc["data"]["path"] == _command(capsys, "milestone", "path", "--json")
    assert "ms-x" in json.dumps(doc["data"]["trees"])


def test_the_forecast_is_the_one_saved_without_its_long_parts(plan, httpd):
    from brain import forecast
    assert _get(httpd, "/v1/forecast")[:2][1]["data"] is None
    forecast.save({"project": "alpha", "as_of": "2026-10-30T08:00:00Z", "milestones": [{"id": "ms-x"}],
                   "items": [{"id": "wi-one"}], "past": {"wi-two": {}}, "inputs": {"a": "b"}})
    data = _get(httpd, "/v1/forecast")[1]["data"]   # a forecast saved since is seen at once
    assert data == {"project": "alpha", "as_of": "2026-10-30T08:00:00Z", "milestones": [{"id": "ms-x"}],
                    "left_out": ["items", "past", "inputs"]}


def test_the_cockpit_gives_states_and_no_session_title(plan, httpd, monkeypatch):
    from brain import cockpit
    row = {"session_id": "s1", "project": "alpha", "title": "A private word", "folder": "/work/alpha",
           "branch": "feat/private", "state": "asking", "age_s": 3, "context": 1000}
    monkeypatch.setattr(cockpit.Sessions, "rows", lambda self, only=None, now=None: [row] if only == {"alpha"} else [])
    status, doc, _ = _get(httpd, "/v1/cockpit")
    assert status == 200
    _valid(doc)
    panels = doc["data"]["panels"]
    assert panels["sessions"]["by_state"]["asking"] == 1 and panels["sessions"]["rows"][0]["session_id"] == "s1"
    assert "rivate" not in json.dumps(doc) and "/work/alpha" not in json.dumps(panels["sessions"])
    _data_valid("cockpit", doc["data"])
    assert [r["id"] for r in panels["frontier"]] == ["wi-one", "wi-wave"] and panels["milestones"]["pending"][0]["items"] == 1


def test_an_unwatched_source_is_read_again_after_a_while(plan, httpd, monkeypatch):
    made = []
    real = apireads.cockpit
    monkeypatch.setattr(apireads, "cockpit", lambda *a: made.append(1) or real(*a))
    _get(httpd, "/v1/cockpit")
    _get(httpd, "/v1/cockpit")
    assert len(made) == 1
    monkeypatch.setitem(apireads.FRESH, "/v1/cockpit", 0.0)
    _get(httpd, "/v1/cockpit")
    assert len(made) == 2


def test_a_journals_new_fragment_is_seen(plan, httpd):
    assert _get(httpd, "/v1/journal")[1]["data"][0]["title"] == "Second"
    (plan / "notes" / "journal").mkdir()
    assert cli.main(["journal", "add", "three", "--title", "Third", "--date", "2026-10-31"]) == 0
    assert list((plan / "notes" / "journal").glob("*.md"))   # a file of its own
    assert _get(httpd, "/v1/journal")[1]["data"][0]["title"] == "Third"


def test_a_text_that_names_a_personal_node_is_left_out_whole(plan, httpd):
    for name, add in (("journal.md", f"\n## 2026-10-31 — Third\n\n- the trip, {LIFE_ITEM}.\n- a word more\n"),
                      ("decisions.md", f"\n## 2026-10-31 — Y (ADR)\n\nAfter {LIFE_ITEM}: go.\n")):
        f = plan / "notes" / name
        f.write_text(f.read_text(encoding="utf-8") + add, encoding="utf-8")
    entries = _get(httpd, "/v1/journal?last=2")[1]["data"]
    assert [e["title"] for e in entries] == ["Second"]
    (plan / "docs" / "x.md").write_text(f"# Spec X\n\n## 1. Goal\n\nFly.\n\n## 2. {LIFE_ITEM}\n\nNo.\n", encoding="utf-8")
    for path in ("/v1/adr/adr-2026-10-31-y", "/v1/specs/spec-x", "/v1/specs/spec-x?toc=1", "/v1/specs/spec-x?section=1"):
        status, doc, _ = _get(httpd, path)
        assert status == 403 and doc["error"]["code"] == "personal_sphere" and LIFE_ITEM not in json.dumps(doc), path
    for path in (f"/v1/adr/{LIFE_ITEM}", f"/v1/specs/{LIFE_ITEM}"):
        status, doc, _ = _get(httpd, path)
        assert status == 404 and LIFE_ITEM not in json.dumps(doc), path


def test_a_spec_is_read_by_its_node_alone(plan, httpd, store):
    (plan / "docs" / "other.md").write_text("# Not a node's\n", encoding="utf-8")
    (plan.parent / "out.md").write_text("# Out of the project\n", encoding="utf-8")
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {id: spec-out, type: Spec, status: active, title: Out, anchor: ../out.md}\n"
                "- {id: spec-conf, type: Spec, status: active, title: Conf, anchor: config.json}\n"
                "- {id: spec-none, type: Spec, status: active, title: Gone, anchor: docs/gone.md}\n")
    for ref in ("docs/other.md", "docs/x.md", "config.json", "doc:alpha:docs/other.md", "wi-one", "spec-out", "spec-conf",
                "spec-none", "spec-nope"):
        status, doc, _ = _get(httpd, "/v1/specs/" + quote(ref, safe=""))
        assert status == 404 and str(plan) not in json.dumps(doc), ref
    assert _get(httpd, "/v1/specs/spec-x?section=9")[0] == 404


@pytest.mark.parametrize("path", ["/v1/journal?last=-1", "/v1/journal?last=x", "/v1/journal?last=1&last=2",
                                  "/v1/features?status=done", "/v1/features?status=have&status=planned",
                                  "/v1/specs/spec-x?toc=1&section=1", "/v1/specs/spec-x?path=docs/other.md",
                                  "/v1/next?all=1", "/v1/cockpit?hours=9999"])
def test_the_new_paths_refuse_what_they_do_not_take(plan, httpd, path):
    assert _get(httpd, path)[0] == 400


def test_no_new_path_reaches_the_network_or_starts_a_brain_command(plan, httpd, monkeypatch, tmp_path, make_repo):
    """Git alone is run, for a read on this machine, and no socket leaves the loopback."""
    motor = make_repo("motor", {"a": "1\n"})
    subprocess.run(["git", "-C", str(motor), "tag", "v0.1.0"], check=True)
    f = plan / "config.json"
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")),
                             "engine": {"repo": "acme/motor", "pin": "v0.1.0", "clone": str(motor)}}), encoding="utf-8")
    _session(tmp_path, monkeypatch, plan, ("Fly", "in_progress"))
    ran, real = [], subprocess.Popen.__init__
    monkeypatch.setattr(subprocess.Popen, "__init__", lambda self, args, *a, **kw: ran.append(args) or real(self, args, *a, **kw))
    reached, connect = [], socket.socket.connect

    def loopback(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ("127.0.0.1", "::1"):
            reached.append(address)
            raise OSError("refused by the test")
        return connect(self, address)
    monkeypatch.setattr(socket.socket, "connect", loopback)
    for path in NEW:
        assert _get(httpd, path)[0] == 200, path
    words = [[str(w) for w in args] for args in ran]
    assert words and not reached
    assert all(Path(w[0]).stem == "git" and not {"fetch", "pull", "push", "ls-remote", "clone"} & set(w) for w in words)


@pytest.mark.parametrize("form", ["{}", "`{}`", "({}).", "claude/{}", "life:{}", "wi-one/{}", "https://x.test/a/{}",
                                  "{}/notes", "_{}_", "{}_b", "@{}", "x={};", "{}-", "- {}:", "{}\\n", "claude-{}",
                                  "{}-notes", "{}--text", "claude%2F{}", "a%252F{}", "x{}", "{}2", "é{}"])
def test_a_personal_id_is_seen_however_it_is_glued(plan, httpd, form):
    said = form.format(LIFE_ITEM)
    _to_owner(plan, {"subject": f"About {said}"}, {"subject": "Which runner?", "item": "wi-one"})
    for name, add in (("journal.md", f"\n## 2026-10-31 — Third\n\nOn {said} now\n"),
                      ("decisions.md", f"\n## 2026-10-31 — Y (ADR)\n\nOn {said} now\n")):
        f = plan / "notes" / name
        f.write_text(f.read_text(encoding="utf-8") + add, encoding="utf-8")
    (plan / "docs" / "x.md").write_text(f"# Spec X\n\nOn {said.upper()} now\n", encoding="utf-8")
    status, doc, _ = _get(httpd, "/v1/journal?last=2")
    assert status == 200 and [e["title"] for e in doc["data"]] == ["Second"] and doc["withheld"] == 1
    _valid(doc)
    assert [_get(httpd, p)[0] for p in ("/v1/adr/adr-2026-10-31-y", "/v1/specs/spec-x")] == [403, 403]
    assert LIFE_ITEM not in json.dumps(_get(httpd, "/v1/queue")[1])


def test_an_id_within_another_is_not_the_personal_one():
    ids = scopes.Ids({LIFE_ITEM, "doc:life:notes/plan.md"})
    assert not ids.named_in("") and not ids.named_in("notes/plan.md")
    known = scopes.Ids({LIFE_ITEM, "trip"}, shared={f"{LIFE_ITEM}-b", f"adr-after-{LIFE_ITEM}-go", "wi-trip-app"})
    assert not known.named_in(f"on {LIFE_ITEM}-b, done")          # another node, that only starts alike
    assert known.named_in(f"on {LIFE_ITEM}-b and {LIFE_ITEM}")
    assert known.named_in(f"see adr-after-{LIFE_ITEM}-go")        # a slug made of a title that names it
    assert known.named_in("a trip") and known.named_in("the-trip") and not known.named_in("wi-trip-app, tripod")
    assert ids.named_in("see (doc:life:notes/plan.md).") and not scopes.Ids().named_in(LIFE_ITEM)


def test_the_alerts_are_counted_and_name_nothing(plan, httpd, monkeypatch):
    from brain import alerts
    found = [alerts.Alert("alpha", f"child:{i}", "warn", "child", f"The {LIFE_TITLE} session", f"stalled on {LIFE_ITEM}")
             for i in range(2)]
    monkeypatch.setattr(alerts, "read_project", lambda *a, **kw: (found, {"branch": "claude/private-word"}))
    for path in ("/v1/status", "/v1/cockpit"):
        status, doc, _ = _get(httpd, path)
        got = doc["data"]["projects"][0]["alerts"] if path == "/v1/status" else doc["data"]["panels"]["alerts"]
        assert status == 200 and got["alerts"] == [{"level": "warn", "source": "child", "count": 2}], path
        assert got["open"] == 2 and got["unread"] == ["branch"]
        assert not [w for w in (LIFE_ITEM, LIFE_TITLE, "private-word") if w in json.dumps(doc)], path


def test_a_sessions_plan_is_given_in_numbers(plan, httpd, tmp_path, monkeypatch):
    _session(tmp_path, monkeypatch, plan, (f"Call the clinic about {LIFE_ITEM}", "in_progress"), ("Rest", "pending"))
    status, doc, _ = _get(httpd, "/v1/cockpit")
    row, = doc["data"]["panels"]["sessions"]["rows"]
    assert status == 200 and row["plan"] == {"step": 1, "total": 2, "done": 0} and "step" not in row
    assert "clinic" not in json.dumps(doc) and LIFE_ITEM not in json.dumps(doc)


@pytest.mark.parametrize("lost", ["a broken file", "the folder"])
def test_no_text_is_served_while_the_personal_ids_are_not_all_known(plan, httpd, lost):
    (plan / "docs" / "x.md").write_text(f"# Spec X\n\n{LIFE_ITEM}\n", encoding="utf-8")
    texts = ("/v1/specs/spec-x", "/v1/journal", "/v1/adr/adr-2026-10-30-x")
    assert [_get(httpd, p)[0] for p in texts] == [403, 200, 200]
    life = plan.parent / "life"
    if lost == "the folder":
        life.rename(plan.parent / "life-moved")
    else:
        (life / "notes" / "graph" / "nodes" / "work.yaml").write_text("- {id: wi-half, title: [\n", encoding="utf-8")
    for path in texts:
        status, doc, _ = _get(httpd, path)
        assert status == 500 and doc["error"]["code"] == "read_failed" and LIFE_ITEM not in json.dumps(doc), path


@pytest.mark.parametrize("lost", ["a broken file", "an odd tag", "the folder"])
def test_an_id_no_store_can_read_is_left_out_and_the_answer_says_so(plan, httpd, store, capfd, lost):
    """While the personal store cannot be read, the ids the shared edges name and no store holds are taken for its."""
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write(f"- {{id: wi-says, type: WorkItem, status: todo, title: After {LIFE_ITEM}}}\n"
                f"- {{id: ms-says, type: Milestone, status: pending, title: Until {LIFE_ITEM}}}\n")
    with (store / "nodes" / "features.yaml").open("a", encoding="utf-8") as f:
        f.write(f"- {{id: feat-says, type: Feature, status: have, title: For {LIFE_ITEM}, props: {{domain: x, value: low}}}}\n")
    _link(store, "wi-says", LIFE_ITEM)
    _link(store, "ms-says", LIFE_ITEM)
    _to_owner(plan, {"subject": f"About {LIFE_ITEM}", "item": "wi-one"})
    paths = ("/v1/status", "/v1/next", "/v1/milestones", "/v1/features", "/v1/cockpit", "/v1/queue", "/v1/queue?all=1")
    for path in paths:
        status, doc, _ = _get(httpd, path)
        assert status == 200 and "unchecked" not in doc and LIFE_ITEM not in json.dumps(doc), path
    life = plan.parent / "life"
    if lost == "the folder":
        life.rename(plan.parent / "life-moved")
    else:
        (life / "notes" / "graph" / "nodes" / "work.yaml").write_text(
            "- {id: wi-half, title: [\n" if lost == "a broken file" else "- {id: wi-half, title: !!bool call the clinic}\n",
            encoding="utf-8")
    for path in (*paths, "/v1/items"):
        status, doc, _ = _get(httpd, path)
        assert status == 200 and doc["unchecked"] == 1, path
        _valid(doc)
        assert LIFE_ITEM not in json.dumps(doc) or path == "/v1/items", path
    assert "clinic" not in capfd.readouterr().err


def test_the_log_of_a_read_that_breaks_gives_no_text(plan, httpd, monkeypatch, capfd):
    def broken(*a):
        raise KeyError("call the clinic")
    monkeypatch.setattr(apireads, "features", broken)
    assert _get(httpd, "/v1/features")[1]["error"]["code"] == "internal_error"
    said = capfd.readouterr().err
    assert "KeyError at test_readapi.py:" in said and "clinic" not in said


def test_the_personal_ids_are_read_once_until_a_store_changes(plan, httpd, monkeypatch):
    made, real = [], scopes.personal_ids
    monkeypatch.setattr(scopes, "personal_ids", lambda *a: made.append(1) or real(*a))
    for path in ("/v1/status", "/v1/features", "/v1/journal"):
        assert _get(httpd, path)[0] == 200
    assert len(made) == 1
    _touch(plan.parent / "life" / "notes" / "graph" / "nodes" / "work.yaml")
    assert _get(httpd, "/v1/journal")[0] == 200 and len(made) == 2


@pytest.mark.parametrize("cls, kept", [("sealed", True), ("confidential", True), ("private", False), ("seald", True)])
def test_a_file_is_served_by_its_own_class(plan, httpd, cls, kept):
    f = plan / "config.json"
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "classes": {"stores": {
        "kept": {"class": cls, "paths": ["docs/**", "notes/journal.md", "notes/decisions.md"]},
        "repo": {"class": "private", "paths": ["**"]}}}}), encoding="utf-8")
    for path in ("/v1/specs/spec-x", "/v1/specs/spec-x?toc=1", "/v1/journal", "/v1/adr/adr-2026-10-30-x", "/v1/adr/wi-two"):
        status, doc, _ = _get(httpd, path)
        assert status == (403 if kept else 200), path
        assert not kept or "fly" not in json.dumps(doc), path
    f.write_text(f.read_text(encoding="utf-8")[:-3], encoding="utf-8")   # half written: no class is known
    for path in ("/v1/specs/spec-x", "/v1/journal", "/v1/adr/adr-2026-10-30-x", "/v1/adr/wi-two"):
        assert _get(httpd, path)[0] == 403, path


def test_a_file_under_a_nested_personal_project_is_kept_back(plan, httpd, store):
    inner = plan / "inner"
    shutil.copytree(plan.parent / "life" / "notes", inner / "notes")
    (inner / "plan.md").write_text("# Its own\n\nA word.\n", encoding="utf-8")
    with (plan / "projects.yaml").open("a", encoding="utf-8") as f:
        f.write("inner: {root: inner, parent: personal}\n")
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {id: spec-in, type: Spec, status: active, title: In, anchor: inner/plan.md}\n")
    status, doc, _ = _get(httpd, "/v1/specs/spec-in")
    assert status == 403 and "A word" not in json.dumps(doc)
    assert _get(httpd, "/v1/specs/spec-x")[0] == 200


def test_a_backlog_held_by_a_personal_project_is_not_planned_here(plan, httpd):
    (plan.parent / "guest").mkdir()
    with (plan / "projects.yaml").open("a", encoding="utf-8") as f:
        f.write("guest: {root: ../guest, backlog: {in: vault, where: {repo: guest}}}\n")
    nodes = plan.parent / "vault" / "notes" / "graph" / "nodes" / "work.yaml"
    nodes.write_text(nodes.read_text(encoding="utf-8") + "- {id: wave-9, type: Milestone, status: pending, title: "
                     "The vault's wave, props: {kind: wave, release: 9.0.0}}\n", encoding="utf-8")
    status, doc, _ = _get(httpd, "/v1/next?project=guest")
    assert status in (403, 404) and "wave" not in json.dumps(doc)
    from brain import projects
    with pytest.raises(apireads.Withheld):
        apireads.next_(projects.load(plan)["guest"], plan, scopes.load(plan))


def test_a_decision_left_out_is_counted_its_title_too(plan, httpd, store):
    (store / "nodes" / "_generated_decisions.yaml").write_text(
        "- {id: adr-2026-10-30-x, type: ADR, title: X, status: active}\n"
        f"- {{id: adr-2026-10-31-y, type: ADR, title: After {LIFE_ITEM}, status: active}}\n", encoding="utf-8")
    with (store / "edges" / "plan.yaml").open("a", encoding="utf-8") as f:
        f.write("- {from: wi-two, to: adr-2026-10-31-y, type: decided_by}\n"
                "- {from: spec-x, to: adr-2026-10-31-y, type: decided_by}\n")
    status, doc, _ = _get(httpd, "/v1/adr/wi-two")
    assert status == 200 and [e["id"] for e in doc["data"]["adrs"]] == ["adr-2026-10-30-x"] and doc["withheld"] == 1
    assert _get(httpd, "/v1/adr/spec-x")[0] == 403
    status, doc, _ = _get(httpd, "/v1/adr/wi-one")   # specified by spec-x: it inherits the decision
    assert status == 200 and doc["data"]["inherited"] == [] and doc["withheld"] == 1 and LIFE_ITEM not in json.dumps(doc)


def test_the_counts_of_the_queue_are_those_of_the_queue_served(plan, httpd):
    _to_owner(plan, {"subject": f"About {LIFE_ITEM}", "item": "wi-one"}, {"subject": "Which runner?", "item": "wi-one"})
    counts = _get(httpd, "/v1/queue")[1]["data"]["counts"]
    for got in (_get(httpd, "/v1/cockpit")[1]["data"]["panels"]["queue"],
                _get(httpd, "/v1/status")[1]["data"]["projects"][0]["decisions"]["queue"]):
        assert {k: v for k, v in got.items() if k != "bands"} == counts


def test_the_quota_names_no_item(plan, httpd):
    from brain import quota
    quota.save_status({"line": "week 10 %", "live": {"items": ["wi-other"]}, "queue": {"first": ["wi-other"]}})
    got = _get(httpd, "/v1/status")[1]["data"]["quota"]
    assert got["line"] == "week 10 %" and "wi-other" not in json.dumps(got)


def test_a_store_that_does_not_load_is_no_missing_decision(plan, httpd, store):
    with (store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {id: odd, type: Unheard, status: todo, title: Odd}\n")
    status, doc, _ = _get(httpd, "/v1/adr/wi-two")
    assert status == 500 and doc["error"]["code"] == "read_failed"


def test_a_features_domain_is_any_text(plan, httpd, store):
    with (store / "nodes" / "features.yaml").open("a", encoding="utf-8") as f:
        f.write("- {id: feat-x, type: Feature, status: have, title: X, props: {domain: machine santé/b, value: low}}\n")
    status, doc, _ = _get(httpd, "/v1/features?domain=" + quote("machine santé/b"))
    assert status == 200 and [r["id"] for r in doc["data"]] == ["feat-x"]


def test_a_spec_is_never_made_for_no_one(plan, httpd, monkeypatch):
    made, real = [], apireads.spec
    monkeypatch.setattr(apireads, "spec", lambda *a: made.append(1) or real(*a))
    assert _get(httpd, "/v1/specs/spec-x")[0] == 200
    _touch(plan / "docs" / "x.md")
    httpd.reader.watch_once()
    assert len(made) == 1


def test_a_project_missing_in_part_is_not_answered_as_whole(plan, httpd, brain):
    reg = brain / "projects.yaml"
    reg.write_text(reg.read_text(encoding="utf-8") + "beta: {root: ../beta}\n", encoding="utf-8")
    for path in NEW:
        status, doc, _ = _get(httpd, f"{path}?project=beta")
        assert status == 404 and doc["error"]["code"] == "not_here", path
