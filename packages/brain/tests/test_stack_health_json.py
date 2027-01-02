"""brain health --json, a declared contract (wi-brain-health-json; docs/formats.md, « Out: the stacks' health »): its v
and keys, the same verdicts and exit codes as the text, a stack that could not be read never shown as running, one bad
stack never costing the others their row, nothing started."""

import json
import os
import re
import socket
import ssl
import subprocess
import sys
import threading
import urllib.error
from pathlib import Path

import pytest
from test_stacks import BUNDLE, CONFIG, PS, Fake, _registry

from brain import cli, contracts, projects, schema, stacks

FIXTURES = Path(__file__).parent / "fixtures" / "formats" / "stack-health" / "v1"
DOC = Path(__file__).resolve().parents[1] / "docs" / "formats.md"
# The contract: what a reader finds in every document. Removing or renaming one is a new v.
KEYS = {"v", "machine", "scope", "stacks", "left_out"}
ROW_KEYS = {"id", "project", "state", "known", "why", "at"}


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _closed(s, where="stack-health") -> list[str]:
    """The places of a schema that refuse an unknown key."""
    out = [where] if isinstance(s, dict) and s.get("additionalProperties") is False else []
    if isinstance(s, dict):
        for k, v in s.items():
            out += _closed(v, f"{where}.{k}")
    return out


def _json(capsys, *argv) -> tuple[int, dict]:
    """The exit code and the document of ``brain health ... --json``, which is all its stdout holds."""
    rc = cli.main(["health", *argv, "--json"])
    doc = json.loads(capsys.readouterr().out)
    assert schema.validate("stack-health", doc, schema.STRICT) == ([], [])
    assert set(doc) == KEYS and all(set(r) == ROW_KEYS for r in doc["stacks"])
    return rc, doc


def _states(doc: dict) -> dict:
    return {r["id"]: r["state"] for r in doc["stacks"]}


def _known(doc: dict) -> dict:
    return {r["id"]: r["known"] for r in doc["stacks"]}


def _whys(doc: dict) -> dict:
    return {r["id"]: r["why"] for r in doc["stacks"]}


# The contract.

def test_the_schema_declares_the_contract():
    s = schema.load("stack-health")
    assert schema.known_v("stack-health") == stacks.HEALTH_V == 1
    assert set(s["required"]) == set(s["properties"]) == KEYS
    stack = s["$defs"]["stack"]
    assert set(stack["required"]) == set(stack["properties"]) == ROW_KEYS
    assert stack["properties"]["state"]["enum"] == list(stacks.STATES) == ["OK", "DOWN", "STALE", "OFF"]
    assert s["properties"]["scope"]["enum"] == list(stacks.SCOPES)
    assert stack["properties"]["id"]["pattern"] == stacks.NAME.pattern
    assert _closed(s) == []   # an unknown key is allowed at every level
    entry = contracts.by_id()["stack-health"]
    assert (entry.kind, entry.version(), entry.schema) == ("output", 1, "schemas/stack-health.schema.json")


@pytest.mark.parametrize("name", ["older.json", "newer.json"])
def test_the_fixtures_follow_the_schema_strict(name):
    assert schema.validate("stack-health", _load(name), schema.STRICT) == ([], [])


def test_a_reader_takes_the_keys_it_knows_and_ignores_the_others():
    newer = _load("newer.json")
    assert set(newer) - KEYS == {"engine"} and set(newer["stacks"][0]) - ROW_KEYS == {"answered_in_ms"}
    known = {**{k: newer[k] for k in KEYS}, "stacks": [{k: r[k] for k in ROW_KEYS} for r in newer["stacks"]]}
    assert schema.validate("stack-health", known, schema.STRICT) == ([], [])
    assert _states(known) == {"kettle": "OK", "oven": "STALE"}


def test_a_higher_v_is_refused():
    errors, _ = schema.validate("stack-health", {**_load("older.json"), "v": 2})
    assert len(errors) == 1 and "v2 is written by brain >" in errors[0]


@pytest.mark.parametrize("change", [{"state": "UNKNOWN"}, {"state": "DOWN", "why": ""}, {"state": "OFF", "why": ""},
                                    {"state": "STALE", "why": ""}, {"known": False}, {"known": "no"},
                                    {"state": "STALE", "why": "x", "known": False}, {"at": "this morning"},
                                    {"id": "The Kettle"}])
def test_a_row_without_its_state_or_its_reason_is_refused(change):
    doc = _load("older.json")
    doc["stacks"][0].update(change)
    assert schema.validate("stack-health", doc)[0]


def test_the_page_s_example_is_a_document_with_every_state():
    section = DOC.read_text(encoding="utf-8").split("**Out: the stacks' health.**")[1].split("\n**Out")[0]
    doc = json.loads(re.search(r"```json\n(.*?)```", section, re.S).group(1))
    assert schema.validate("stack-health", doc, schema.STRICT) == ([], [])
    assert all(f"| `{st}` |" in section for st in stacks.STATES)
    assert all(f"`{key}`" in section for key in (KEYS | ROW_KEYS) - {"v"})


# The same verdicts and exit codes as the text.

@pytest.mark.parametrize("up, fail, off, want", [
    ({"docker", "gitnexus"}, {CONFIG: (0, "gitnexus aaa\n"), PS: (0, "gitnexus aaa\n")}, {},
     {"docker": "OK", "gitnexus": "OK"}),
    ({"docker"}, {}, {}, {"docker": "OK", "gitnexus": "DOWN"}),
    ({"docker", "gitnexus"}, {CONFIG: (0, "gitnexus aaa\n"), PS: (0, "gitnexus old\n")}, {},
     {"docker": "OK", "gitnexus": "STALE"}),
    ({"docker"}, {}, {"gitnexus": "outside this machine's profile"}, {"docker": "OK", "gitnexus": "OFF"}),
    (set(), {}, {"gitnexus": "outside this machine's profile"}, {"docker": "DOWN", "gitnexus": "OFF"}),
])
def test_the_document_gives_the_text_s_verdicts_and_its_exit_code(tmp_path, monkeypatch, capsys, up, fail, off, want):
    _registry(tmp_path, monkeypatch)
    fake = Fake(monkeypatch, up=up, fail=fail)
    monkeypatch.setattr(stacks, "profile_off", lambda reg, root=None: off)
    text_rc = stacks.main("health", [], True)
    lines = capsys.readouterr().out.splitlines()
    fake.calls.clear()
    rc, doc = _json(capsys, "--all")
    assert _states(doc) == want and rc == text_rc == (1 if {"DOWN", "STALE"} & set(want.values()) else 0)
    assert (doc["v"], doc["scope"], doc["left_out"]) == (1, "all", [])
    assert [r["project"] for r in doc["stacks"]] == ["infra", "app"]
    assert all(_known(doc).values())   # refused, or ended with an error: a verdict
    for line, r in zip(lines, doc["stacks"], strict=True):   # the line's words open the row's reason
        head = f"{r['id']} {r['state']}"
        assert line == head or (line.startswith(f"{head}: ") and r["why"].startswith(line[len(head) + 2:]))
    started = [c for c in fake.calls if c[0] == "spawn" or c[1] not in (CONFIG, PS)]
    assert started == []   # it only reads


def test_a_stack_off_says_too_why_its_check_did_not_pass(tmp_path, monkeypatch, capsys):
    _registry(tmp_path, monkeypatch)
    Fake(monkeypatch, missing={"docker"})
    monkeypatch.setattr(stacks, "profile_off", lambda reg, root=None: {"docker": "outside this machine's profile"})
    rc, doc = _json(capsys, "docker")
    assert rc == 0 and _whys(doc) == {
        "docker": "outside this machine's profile; its check did not pass: docker not found"}
    assert _known(doc) == {"docker": False}   # off, and whether it runs is not known
    assert stacks.state(stacks.load()["docker"], "off") == ("OFF", "off")


@pytest.mark.parametrize("config, ps, missing, why", [
    ((1, "no configuration file provided"), (0, ""), (),
     "docker compose config exited 1: no configuration file provided"),
    ((None, ""), (0, ""), (), "docker compose config: no answer in 15 s"),
    ((0, "a word too many here\n"), (0, ""), (), "docker compose config gave no hash for its services"),
    ((0, "gitnexus aaa\n"), (1, ""), (), "docker compose ps exited 1"),
    ((0, "gitnexus aaa\n"), (0, "gitnexus aaa\n"), ("docker",), "docker not found"),
])
def test_a_running_stack_not_compared_with_its_file_says_so(tmp_path, monkeypatch, capsys, config, ps, missing, why):
    """It answered, so it runs; whether it is up to date is not known, and an empty reason would say that it is."""
    _registry(tmp_path, monkeypatch)
    Fake(monkeypatch, up={"docker", "gitnexus"}, fail={CONFIG: config, PS: ps}, missing=missing)
    rc, doc = _json(capsys, "gitnexus")
    assert rc == 0 and _states(doc) == {"gitnexus": "OK"} and _known(doc) == {"gitnexus": True}
    assert _whys(doc) == {"gitnexus": f"not compared with its compose file: {why}"}
    s = stacks.load()["gitnexus"]
    assert stacks.state(s) == ("OK", stacks.UNCOMPARED) and stacks.drift(s) == ""   # what brain status reads, as on main
    assert stacks.main("health", ["gitnexus"]) == 0 and capsys.readouterr().out == "gitnexus OK\n"   # the text line


# A stack that could not be read.

def _server(answer: bytes | None, held: list) -> int:
    """A local port that accepts, then answers ``answer`` as it is, or stays silent (None)."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    held.append(s)

    def serve():
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            held.append(c)
            if answer is not None:
                c.recv(4096)
                c.sendall(answer)
                c.close()
    threading.Thread(target=serve, daemon=True).start()
    return s.getsockname()[1]


def test_a_check_that_fails_is_never_a_running_stack_and_keeps_the_others_rows(tmp_path, monkeypatch, capsys):
    """Real ports and real commands: each way a check fails gives its own row and its own reason."""
    held: list = []
    py = Path(sys.executable).as_posix()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        closed = s.getsockname()[1]
    try:
        urls = {"garbage": _server(b"\x00\x01 not http\r\n\r\n", held), "empty": _server(b"", held),
                "silent": _server(None, held), "closed": closed,
                "error": _server(b"HTTP/1.1 503 Busy\r\nContent-Length: 0\r\n\r\n", held),
                "login": _server(b"HTTP/1.1 401 Who\r\nContent-Length: 0\r\n\r\n", held),
                "lost": _server(b"HTTP/1.1 302 Found\r\nContent-Length: 0\r\n\r\n", held),
                "moved": _server(b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:%d/\r\n\r\n" % closed, held),
                "fine": _server(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n", held)}
        decl = [f"{n}: {{start: [a], health: {{urls: ['http://127.0.0.1:{port}/']}}}}" for n, port in urls.items()]
        decl += [f"both: {{start: [a], health: {{urls: ['http://127.0.0.1:{urls['fine']}/'], "
                 f"cmd: ['{py}', -c, 'raise SystemExit(1)']}}}}",
                 *(f"sh{n}: {{start: [a], health: {{cmd: ['{py}', -c, 'raise SystemExit({n})']}}}}"
                   for n in (126, 127)),
                 f"exits: {{start: [a], health: {{cmd: ['{py}', -c, 'raise SystemExit(\"refused by the lab\")']}}}}",
                 f"nofolder: {{start: [a], cwd: gone, health: {{cmd: ['{py}', -c, pass]}}}}",
                 "notool: {start: [a], health: {cmd: [no-such-tool-here, info]}}",
                 "noscheme: {start: [a], health: {urls: ['localhost:4173/health']}}"]
        _registry(tmp_path, monkeypatch, text=f"lab: {{root: '{tmp_path.as_posix()}', stacks: {{{', '.join(decl)}}}}}")
        rc, doc = _json(capsys, "--all")
    finally:
        for s in held:
            s.close()
    assert rc == 1
    told = {"fine": "OK"} | dict.fromkeys(("closed", "error", "login", "lost", "moved", "exits", "both"), "DOWN")
    untold = ("garbage", "empty", "silent", "nofolder", "notool", "noscheme", "sh126", "sh127")   # no verdict: no fault
    assert _states(doc) == told | dict.fromkeys(untold, "DOWN")
    assert _known(doc) == dict.fromkeys(told, True) | dict.fromkeys(untold, False)
    why = _whys(doc)
    assert why["garbage"].startswith("could not be read (BadStatusLine") and why["fine"] == ""
    assert why["silent"].endswith("timed out") and why["error"].endswith("HTTP 503") and why["empty"] and why["closed"]
    assert why["exits"].endswith("exited 1: refused by the lab")
    assert why["nofolder"].startswith("could not be read (") and why["notool"] == "no-such-tool-here not found"


def test_a_check_that_never_ends_is_given_up_and_the_next_stack_is_read(tmp_path, monkeypatch, capsys):
    _registry(tmp_path, monkeypatch)
    fake = Fake(monkeypatch, up={"docker", "gitnexus"})
    release = threading.Event()
    monkeypatch.setattr(stacks, "READ_LIMIT", 0.2)
    real = fake.run
    monkeypatch.setattr(stacks, "_run", lambda argv, cwd, timeout: release.wait(30) and (0, "")
                        if argv[1:] == ["info"] else real(argv, cwd, timeout))
    try:
        rc, doc = _json(capsys, "--all")
        assert rc == 1 and _states(doc) == {"docker": "DOWN", "gitnexus": "OK"}
        assert _known(doc) == {"docker": False, "gitnexus": True}
        assert _whys(doc)["docker"] == "no answer in 0.2 s"
        monkeypatch.setattr(stacks, "_run", lambda argv, cwd, timeout: release.wait(30) and (0, ""))
        rc, doc = _json(capsys, "gitnexus")   # it answered; only the comparison with its file never ended
        assert rc == 0 and _whys(doc) == {"gitnexus": "not compared with its compose file: no answer in 0.2 s"}
    finally:
        release.set()


def test_a_command_out_of_time_and_a_bundle_not_applied_are_not_known(tmp_path, monkeypatch, capsys, brain_home):
    _registry(tmp_path, monkeypatch, BUNDLE)
    Fake(monkeypatch)
    monkeypatch.setattr(stacks, "_run", lambda argv, cwd, timeout: (None, ""))
    _, doc = _json(capsys, "docker", "db")
    assert _whys(doc)["docker"] == "docker info: no answer in 15 s" and "not applied" in _whys(doc)["db"]
    assert _known(doc) == {"docker": False, "db": False}   # no answer; nothing asked
    why = stacks.state(stacks.load()["docker"])[1]
    assert type(why) is str   # what the text, brain status and brain bundle carry stays a plain string


@pytest.mark.parametrize("code, known", [
    (1, True), (2, True), (125, True), (255, True),                  # the command's own error
    (126, False), (127, False), (9009, False),                       # a shell that did not run its tool
    (-9, False), (-11, False), (0xC0000005, False)])                 # killed, or crashed on Windows
def test_a_command_s_error_is_a_verdict_unless_it_was_killed_or_never_ran(tmp_path, monkeypatch, capsys, code, known):
    _registry(tmp_path, monkeypatch)
    Fake(monkeypatch)
    monkeypatch.setattr(stacks, "_run", lambda argv, cwd, timeout: (code, "no"))
    rc, doc = _json(capsys, "docker")
    assert rc == 1 and (_states(doc), _known(doc)) == ({"docker": "DOWN"}, {"docker": known})
    assert _whys(doc) == {"docker": f"docker info exited {code}: no"}   # the text's words, whatever the side


@pytest.mark.parametrize("reason, known", [
    (ConnectionRefusedError(111, "refused"), True), (TimeoutError("timed out"), False),
    (ConnectionResetError(104, "reset"), False), (socket.gaierror(-2, "unknown name"), False),
    (ssl.SSLError("bad certificate"), False), (OSError(113, "no route"), False), ("unknown url type: x", False)])
def test_only_a_refusal_is_a_verdict_among_the_connection_errors(monkeypatch, reason, known):
    class Opener:
        def open(self, url, timeout):
            raise urllib.error.URLError(reason)
    monkeypatch.setattr(stacks.urllib.request, "build_opener", lambda *handlers: Opener())
    why = stacks._probe_url("http://127.0.0.1:1/", 1)
    assert why and isinstance(why, stacks.Untold) is not known


def _wrapped(outer: Exception, cause: BaseException | None, context: BaseException | None = None) -> Exception:
    outer.__cause__, outer.__context__ = cause, context
    return outer


@pytest.mark.parametrize("exc, known", [
    # a redirect to ftp:// whose port refuses: urllib says « ftp error: ... », raised from the refusal
    (_wrapped(urllib.error.URLError("ftp error: [Errno 111] Connection refused"), ConnectionRefusedError(111, "r")),
     True),
    # a refusal only met on the way, while another error is the answer (two addresses tried): not a verdict
    (_wrapped(urllib.error.URLError(TimeoutError("timed out")), None, ConnectionRefusedError(111, "r")), False),
    (_wrapped(urllib.error.URLError("ftp error: timed out"), TimeoutError("timed out")), False)])
def test_a_refusal_is_read_where_it_was_raised_from(monkeypatch, exc, known):
    class Opener:
        def open(self, url, timeout):
            raise exc
    monkeypatch.setattr(stacks.urllib.request, "build_opener", lambda *handlers: Opener())
    why = stacks._probe_url("http://127.0.0.1:1/", 1)
    assert why and isinstance(why, stacks.Untold) is not known


def test_the_first_check_that_does_not_pass_decides(tmp_path, monkeypatch, capsys):
    """As the text: the order declared, the rest not asked; a silence first is not known, though the next refuses."""
    _registry(tmp_path, monkeypatch, text=f"lab: {{root: '{tmp_path.as_posix()}', stacks: {{"
              "a: {start: [x], health: {urls: [s, r]}}, b: {start: [x], health: {urls: [r, s]}}}}")
    asked = []
    monkeypatch.setattr(stacks, "_probe_url", lambda url, timeout: asked.append(url) or (
        stacks.Untold("timed out") if url == "s" else "refused"))
    _, doc = _json(capsys, "--all")
    assert asked == ["s", "r"] and _known(doc) == {"a": False, "b": True}


def test_the_reason_holds_no_secret_and_no_escape_sequence(tmp_path, monkeypatch, capsys):
    key = "ghp_" + "a1B2" * 9
    _registry(tmp_path, monkeypatch, text=f"lab: {{root: '{tmp_path.as_posix()}', stacks: {{"
              "a: {start: [x], health: {cmd: [a]}}, b: {start: [x], health: {cmd: [b]}}, "
              "c: {start: [x], health: {urls: ['http://ada:hunter2@127.0.0.1:1/']}}}}")   # invented, gitleaks:allow
    Fake(monkeypatch)
    monkeypatch.setattr(stacks, "_run", lambda argv, cwd, timeout: (
        1, f"error: bad token {key}" if argv[0] == "a" else "\x1b[31merror\x1b[0m: no"))
    _, doc = _json(capsys, "--all")
    why = _whys(doc)
    assert key not in why["a"] and "hunter2" not in why["c"] and all(why.values())
    assert why["b"].isprintable() and why["b"].startswith("b exited 1:") and _states(doc)["a"] == "DOWN"


def test_a_row_s_time_is_taken_before_its_check(tmp_path, monkeypatch, capsys):
    _registry(tmp_path, monkeypatch)
    fake = Fake(monkeypatch, up={"docker", "gitnexus"})
    seen = []
    times = iter(["2026-12-17T09:00:00Z", "2026-12-17T09:00:20Z"])
    monkeypatch.setattr(stacks, "_now", lambda: seen.append("at") or next(times))
    monkeypatch.setattr(stacks, "_probe_url", lambda url, timeout: seen.append("url") or fake.probe(url, timeout))
    _, doc = _json(capsys, "--all")
    assert [r["at"] for r in doc["stacks"]] == ["2026-12-17T09:00:00Z", "2026-12-17T09:00:20Z"]
    assert seen == ["at", "at", "url", "url"]


# What a document covers.

def test_the_scope_says_what_was_asked(tmp_path, monkeypatch, capsys, brain_home):
    _registry(tmp_path, monkeypatch, BUNDLE)
    Fake(monkeypatch, up={"docker"})
    monkeypatch.setattr(stacks, "profile_off", lambda reg, root=None: {})
    monkeypatch.setenv("BRAIN_MACHINE", "Workshop")
    assert _json(capsys) == (0, {"v": 1, "machine": "workshop", "scope": "watched", "stacks": [],
                                 "left_out": []})   # no watched stack: an empty document, not a sentence
    got = {a: (d["scope"], [r["id"] for r in d["stacks"]]) for a in ("docker", "b", "--all")
           for _, d in [_json(capsys, a)]}
    assert got == {"docker": ("named", ["docker"]), "b": ("named", ["db", "ui"]),   # a bundle: its components
                   "--all": ("all", ["docker", "gitnexus", "db", "ui"])}
    _, doc = _json(capsys, "db")
    assert _states(doc) == {"db": "DOWN"} and "bundle b not applied" in _whys(doc)["db"]


def test_one_project_s_document_holds_its_stacks_alone(tmp_path, monkeypatch, capsys):
    _registry(tmp_path, monkeypatch, "bare: {root: x}\n")
    monkeypatch.setattr(stacks.Stack, "watch", True)   # every stack watched: bare's document still holds none of them
    Fake(monkeypatch, up={"docker"})
    rc, doc = _json(capsys, "--project", "infra")   # app's stack is down: not infra's exit code
    assert rc == 0 and (doc["scope"], _states(doc)) == ("project", {"docker": "OK"})
    rc, doc = _json(capsys, "--project", "app")
    assert rc == 1 and _states(doc) == {"gitnexus": "DOWN"}
    rc, doc = _json(capsys, "--project", "bare")
    assert rc == 0 and (doc["scope"], doc["stacks"]) == ("project", [])


@pytest.mark.parametrize("argv, want", [
    (["--all"], "all"), ([], "watched"), (["gitnexus"], "named"), (["--project", "app"], "project"),
    (["--project", "app", "--all"], "project"), (["gitnexus", "--project", "app"], "named")])
def test_the_scope_of_each_way_to_ask(tmp_path, monkeypatch, capsys, argv, want):
    _registry(tmp_path, monkeypatch)
    Fake(monkeypatch, up={"docker", "gitnexus"})
    assert _json(capsys, *argv)[1]["scope"] == want


def test_a_project_whose_stacks_are_not_read_is_left_out_by_name(tmp_path, monkeypatch, capsys):
    """Not cloned here, a typo in its access, a root another project holds: named with its reason, never silent."""
    web = "stacks: {NAME: {start: [a], health: {cmd: [b]}}}"
    _registry(tmp_path, monkeypatch, "far: {root: not-cloned, stacks: ops/stacks.yaml}\n"
              f"typo: {{root: t, access: raed, {web.replace('NAME', 'one')}}}\n"
              f"twin: {{root: {tmp_path.as_posix()}/app, {web.replace('NAME', 'two')}}}\n"
              "quiet: {root: q, access: raed}\n")
    Fake(monkeypatch, up={"docker", "gitnexus"})
    rc, doc = _json(capsys, "--all")
    left = {p["project"]: p["why"] for p in doc["left_out"]}
    assert rc == 0 and list(left) == ["far", "typo", "twin"]   # quiet declares no stack: nothing is missing
    assert "not on this machine" in left["far"] and "'raed'" in left["typo"] and "not loaded" in left["twin"]
    assert _states(doc) == {"docker": "OK", "gitnexus": "OK"}
    assert list({p["project"]: p for p in _json(capsys, "gitnexus")[1]["left_out"]}) == list(left)
    assert _json(capsys, "--project", "app")[1]["left_out"] == []   # another project's gap is not app's
    assert [p["project"] for p in _json(capsys, "--project", "far")[1]["left_out"]] == ["far"]


@pytest.mark.parametrize("says_no", [False, True])
def test_a_root_that_does_not_answer_is_left_out_with_its_reason(tmp_path, monkeypatch, capsys, says_no):
    """A share that does not answer is no project gone: its stacks have no row, and the reader is told so."""
    from test_alerts_unread import _dead
    far = tmp_path / "far"
    far.mkdir()
    (far / "stacks.yaml").write_text("toaster: {start: [a], health: {cmd: [b]}}\n", encoding="utf-8")
    _registry(tmp_path, monkeypatch, f"far: {{root: {far.as_posix()}, stacks: stacks.yaml}}\n")
    Fake(monkeypatch, up={"docker", "gitnexus"})
    with monkeypatch.context() as m:
        _dead(m, far, says_no)
        rc, doc = _json(capsys, "--all")
    assert rc == 0 and _states(doc) == {"docker": "OK", "gitnexus": "OK"}
    assert doc["left_out"] == [{"project": "far", "why": "its root does not answer (OSError): its stacks are not read"}]


# The personal sphere (LIFE-3): a data output leaves it out, as brain serve and brain graphs --all do.

PERSONAL_LIFE = """\
life:
  root: {tmp}/life
  parent: personal
  stacks:
    kettle: {{start: [kettle-up], health: {{cmd: [kettle-check]}}, watch: true}}
"""
PERSONAL_VAULT = "vault: {{root: {tmp}/vault, classes: {{floor: confidential}}, stacks: ops/stacks.yaml}}\n"


def _sphere(tmp_path, monkeypatch, *extra) -> None:
    """The registry with the projects ``extra`` adds, and a scope tree that declares the sphere personal."""
    _registry(tmp_path, monkeypatch, "".join(e.format(tmp=tmp_path.as_posix()) for e in extra))
    tree = tmp_path / "scopes.yaml"
    tree.write_text("v: 1\nscopes:\n  personal: {type: sphere, title: Personal}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_SCOPES", str(tree))


@pytest.mark.parametrize("argv, rows", [(["--all"], {"docker", "gitnexus"}), ([], set()), (["gitnexus"], {"gitnexus"}),
                                        (["--project", "life"], set())])
def test_a_stack_of_the_personal_sphere_has_no_row_and_its_project_one_fixed_line(tmp_path, monkeypatch, capsys, argv,
                                                                                    rows):
    _sphere(tmp_path, monkeypatch, PERSONAL_LIFE)
    fake = Fake(monkeypatch, up={"docker", "gitnexus"})
    assert stacks.hidden() == {"life"}
    rc, doc = _json(capsys, *argv)
    assert rc == 0 and set(_states(doc)) == rows
    assert doc["left_out"] == [{"project": "life", "why": stacks.PERSONAL}]
    assert "kettle" not in json.dumps(doc) and not any("kettle" in c[1] for c in fake.calls)   # never checked
    assert _json(capsys, "--project", "app")[1]["left_out"] == []   # app's reading is app's alone


def test_the_text_still_reads_every_sphere(tmp_path, monkeypatch, capsys):
    """brain health, in the owner's own terminal, is not a data output: its lines and its exit code stay as they were."""
    _sphere(tmp_path, monkeypatch, PERSONAL_LIFE)
    Fake(monkeypatch, up={"docker", "gitnexus"}, fail={"kettle-check": (1, "the kettle is cold")})
    assert cli.main(["health"]) == 1
    assert capsys.readouterr().out == "kettle DOWN: kettle-check exited 1: the kettle is cold\n"
    rc, doc = _json(capsys)   # the same machine, the same stacks: the document has nothing to fail on
    assert (rc, doc["stacks"], doc["left_out"]) == (0, [], [{"project": "life", "why": stacks.PERSONAL}])


@pytest.mark.parametrize("text", ["safe-of-aunt-ida: {start: [open\n", "- safe-of-aunt-ida\n", None])
def test_a_stacks_file_of_the_personal_sphere_that_does_not_load_stops_nothing_and_says_nothing(tmp_path, monkeypatch,
                                                                                                capsys, text):
    _sphere(tmp_path, monkeypatch, PERSONAL_VAULT)
    ops = tmp_path / "vault" / "ops"
    ops.mkdir(parents=True)
    if text is not None:
        (ops / "stacks.yaml").write_text(text, encoding="utf-8")
    Fake(monkeypatch, up={"docker", "gitnexus"})
    for argv in (["--all"], ["gitnexus"], ["--project", "vault"]):
        rc = cli.main(["health", *argv, "--json"])
        out, err = capsys.readouterr()
        doc = json.loads(out)
        assert rc == 0 and err == "" and set(_states(doc)) <= {"docker", "gitnexus"}
        assert doc["left_out"] == [{"project": "vault", "why": stacks.PERSONAL}]
        assert not re.search(r"aunt|ops|stacks\.yaml|confidential|does not load|not found", out)
    assert cli.main(["health", "--all"]) == 2   # the text reads it, and stops on it, as before
    assert "vault: stacks" in capsys.readouterr().err


def test_a_stack_of_the_personal_sphere_named_is_unknown_to_the_document(tmp_path, monkeypatch, capsys):
    _sphere(tmp_path, monkeypatch, PERSONAL_LIFE)
    Fake(monkeypatch, up={"docker", "gitnexus"})
    assert cli.main(["health", "kettle", "--json"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "unknown stack(s) kettle (declared: docker, gitnexus)" in err   # its siblings never named
    for name in ("kettle", "gitnexus", "nothing-here"):   # with --project of the sphere, any name is refused
        assert cli.main(["health", "--project", "life", name, "--json"]) == 2
        out, err = capsys.readouterr()
        assert out == "" and "--json reads no stack of life, of the personal sphere" in err


def test_a_dependency_on_the_personal_sphere_is_checked_as_the_text_checks_it(tmp_path, monkeypatch, capsys):
    """A named stack's dependencies are checked over every declaration, the personal sphere's unseen, as the text
    does: one of the sphere is no error, an unknown one or a cycle is, in the words of the stacks read."""
    toaster = "toast:\n  root: {tmp}/toast\n  stacks:\n    toaster: {{start: [t], health: {{cmd: [t-check]}}, " \
              "depends_on: [kettle]}}\n    bread: {{start: [t], health: {{cmd: [t-check]}}, depends_on: [flour]}}\n" \
              "    egg: {{start: [t], health: {{cmd: [t-check]}}, depends_on: [hen]}}\n" \
              "    hen: {{start: [t], health: {{cmd: [t-check]}}, depends_on: [egg]}}\n"
    _sphere(tmp_path, monkeypatch, PERSONAL_LIFE, toaster)
    Fake(monkeypatch, up={"docker", "gitnexus"})
    rc, doc = _json(capsys, "toaster")
    assert rc == 0 and _states(doc) == {"toaster": "OK"} and _known(doc) == {"toaster": True}
    assert cli.main(["health", "toaster"]) == 0 and capsys.readouterr().out == "toaster OK\n"   # the text, as before
    for name, why in (("bread", "depends on unknown stack 'flour'"), ("egg", "dependency cycle: egg -> hen -> egg")):
        assert cli.main(["health", name]) == 2 and why in capsys.readouterr().err   # the text
        assert cli.main(["health", name, "--json"]) == 2   # the document, the same
        out, err = capsys.readouterr()
        assert out == "" and why in err
    assert cli.main(["health", "nothing-here", "--json"]) == 2 and capsys.readouterr().out == ""


def test_a_stack_the_personal_sphere_brings_into_the_profile_keeps_the_text_s_state(tmp_path, monkeypatch, capsys):
    """kettle, in the profile, needs docker: the text reads docker DOWN, not OFF, and so does the document."""
    _sphere(tmp_path, monkeypatch, PERSONAL_LIFE.replace("watch: true", "depends_on: [docker], watch: true"))
    Fake(monkeypatch, up={"gitnexus"})
    on_by_kettle = lambda root, reg: {n: "outside this machine's profile" for n in reg   # noqa: E731
                                      if n == "docker" and "kettle" not in reg}
    monkeypatch.setattr(stacks, "profile_off", lambda reg, root=None: on_by_kettle(root, reg))
    assert cli.main(["health", "docker"]) == 1 and capsys.readouterr().out.startswith("docker DOWN")
    rc, doc = _json(capsys, "--all")
    assert rc == 1 and _states(doc) == {"docker": "DOWN", "gitnexus": "OK"}
    assert "kettle" not in json.dumps(doc)


def test_the_sphere_is_that_of_the_registry_the_stacks_come_from(tmp_path, monkeypatch, capsys):
    """No --root: the configuration's folder holds an older registry without life, the pointer names the one with it.
    The tree is built over the registry the stacks are read from, and a project it does not hold fails closed."""
    from brain import paths
    brain, older = tmp_path / "brain", tmp_path / "older"
    for d in (brain, older):
        d.mkdir()
        (d / "config.json").write_text("{}\n", encoding="utf-8")
    _sphere(tmp_path, monkeypatch, PERSONAL_LIFE)
    (brain / "projects.yaml").write_text((tmp_path / "projects.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    (older / "projects.yaml").write_text("infra: {root: x}\n", encoding="utf-8")
    monkeypatch.delenv("BRAIN_PROJECTS")
    monkeypatch.setenv("BRAIN_CONFIG", str(older / "config.json"))
    paths.brain_home().mkdir(parents=True, exist_ok=True)
    (paths.brain_home() / "personal.json").write_text(json.dumps({"root": str(brain)}), encoding="utf-8")
    assert projects.registry_file() == brain / "projects.yaml"
    Fake(monkeypatch, up={"docker", "gitnexus"}, fail={"kettle-check": (1, "the kettle is cold")})
    assert stacks.hidden() == {"life"}
    rc, doc = _json(capsys, "--all")
    assert rc == 0 and "kettle" not in _states(doc) and doc["left_out"] == [{"project": "life", "why": stacks.PERSONAL}]


@pytest.mark.parametrize("place", ["parent: nowhere-declared", "classes: {{floor: confidental}}"])
def test_a_project_the_scope_tree_cannot_judge_fails_closed(tmp_path, monkeypatch, capsys, place):
    """A parent nothing declares, or a class floor that is no class: a doubt counts as personal (brain.scopes.personal)."""
    _sphere(tmp_path, monkeypatch, PERSONAL_LIFE.replace("parent: personal", place))
    Fake(monkeypatch, up={"docker", "gitnexus"})
    rc, doc = _json(capsys, "--all")
    assert rc == 0 and set(_states(doc)) == {"docker", "gitnexus"}
    assert doc["left_out"] == [{"project": "life", "why": stacks.PERSONAL}]


def test_a_project_of_the_personal_sphere_is_named_by_the_fixed_line_whatever_else_holds(tmp_path, monkeypatch,
                                                                                         capsys):
    """Its root not on this machine, its entry not loaded: only the fixed line, never what is the matter with it."""
    far = "far: {{root: {tmp}/not-cloned, parent: personal, stacks: ops/stacks.yaml}}\n"
    typo = ("typo: {{root: t, parent: personal, access: raed,\n"
            "  stacks: {{one: {{start: [a], health: {{cmd: [b]}}}}}}}}\n")
    _sphere(tmp_path, monkeypatch, far, typo)
    Fake(monkeypatch, up={"docker", "gitnexus"})
    rc, doc = _json(capsys, "--all")
    assert rc == 0 and doc["left_out"] == [{"project": n, "why": stacks.PERSONAL} for n in ("far", "typo")]
    for name in ("far", "typo"):   # --project of it: not looked up, so nothing of its entry is said
        rc = cli.main(["health", "--project", name, "--json"])
        out, err = capsys.readouterr()
        assert (rc, err) == (0, "") and json.loads(out)["left_out"] == [{"project": name, "why": stacks.PERSONAL}]


BAD_SIBLING = "    bad: {{start: [a], health: {{cmd: [b]}}, timeout: abc}}\n"   # a stack that does not load


@pytest.mark.parametrize("sphere", [PERSONAL_LIFE, PERSONAL_LIFE + BAD_SIBLING])
def test_a_name_is_an_adapter_s_by_the_stacks_the_document_reads(tmp_path, monkeypatch, capsys, sphere):
    """Whether a name is a graph adapter's is told by the stacks read, so the personal sphere's declarations, sound or
    not, change nothing."""
    from brain import graphadapters
    assert "jsonld" in graphadapters.names(None)
    _sphere(tmp_path, monkeypatch, sphere)
    Fake(monkeypatch, up={"docker", "gitnexus"})
    assert cli.main(["health", "jsonld", "--json"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "--json gives the stacks' states only; jsonld: without --json" in err


def test_one_stack_of_the_sphere_that_does_not_load_costs_its_siblings_nothing(tmp_path, monkeypatch, capsys):
    """kettle still brings docker into the profile, and still answers a dependency, beside a sibling that is broken."""
    toaster = "toast:\n  root: {tmp}/toast\n  stacks:\n    toaster: {{start: [t], health: {{cmd: [t-check]}}, " \
              "depends_on: [kettle]}}\n"
    _sphere(tmp_path, monkeypatch, PERSONAL_LIFE.replace("watch: true", "depends_on: [docker], watch: true")
            + BAD_SIBLING, toaster)
    Fake(monkeypatch, up={"gitnexus"})
    monkeypatch.setattr(stacks, "profile_off", lambda reg, root=None: {} if "kettle" in reg else
                        {"docker": "outside this machine's profile"})
    rc, doc = _json(capsys, "--all")
    assert rc == 1 and _states(doc)["docker"] == "DOWN"
    assert _json(capsys, "toaster")[1]["stacks"][0]["id"] == "toaster"


def test_a_dependency_fault_through_the_sphere_is_said_without_its_stacks(tmp_path, monkeypatch, capsys):
    """A cycle through kettle, or kettle's own unknown dependency: exit 2 as in the text, by one fixed sentence that
    neither calls kettle unknown nor names what it needs; a fault outside the sphere keeps its own words."""
    sphere = PERSONAL_LIFE.replace("watch: true", "depends_on: [toaster, flour], watch: true")
    toaster = "toast:\n  root: {tmp}/toast\n  stacks:\n    toaster: {{start: [t], health: {{cmd: [t-check]}}, " \
              "depends_on: [kettle]}}\n    egg: {{start: [t], health: {{cmd: [t-check]}}, depends_on: [hen]}}\n" \
              "    hen: {{start: [t], health: {{cmd: [t-check]}}, depends_on: [egg]}}\n"
    _sphere(tmp_path, monkeypatch, sphere, toaster)
    Fake(monkeypatch, up={"docker", "gitnexus"})
    assert cli.main(["health", "toaster"]) == 2 and "dependency cycle" in capsys.readouterr().err   # the text
    assert cli.main(["health", "toaster", "--json"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "toaster: a dependency through the personal sphere does not resolve" in err
    assert "unknown" not in err and "flour" not in err
    assert cli.main(["health", "egg", "--json"]) == 2 and "dependency cycle: egg -> hen -> egg" in capsys.readouterr().err


def test_a_why_of_left_out_passes_the_secret_scan(tmp_path, monkeypatch, capsys):
    token = "ghp_" + "a1B2" * 9   # the shape of a key, made up: gitleaks:allow
    _registry(tmp_path, monkeypatch, f"odd: {{root: o, access: {token}, stacks: {{one: {{start: [a], health: "
              "{cmd: [b]}}}}\n")
    Fake(monkeypatch, up={"docker", "gitnexus"})
    rc, doc = _json(capsys, "--all")
    assert rc == 0 and [p["project"] for p in doc["left_out"]] == ["odd"] and token not in json.dumps(doc)


def test_the_profile_is_the_asked_root_s(tmp_path, monkeypatch, capsys):
    _registry(tmp_path, monkeypatch)
    Fake(monkeypatch)
    seen = []
    monkeypatch.setattr(stacks, "profile_off", lambda reg, root=None: seen.append(root) or {})
    assert cli.main(["--root", str(tmp_path), "health", "--all", "--json"]) == 1
    assert seen == [tmp_path.resolve()]


def test_a_time_is_utc_and_the_wait_for_one_check_is_the_minute_the_page_says():
    import time
    from datetime import datetime, timedelta, timezone
    was = os.environ.get("TZ")
    if hasattr(time, "tzset"):   # a zone far from UTC, so that a local time labelled Z is caught on a UTC runner
        os.environ["TZ"] = "UTC-09:30"
        time.tzset()
    try:
        at = datetime.strptime(stacks._now(), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    finally:
        if was is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = was
        if hasattr(time, "tzset"):
            time.tzset()
    assert abs(datetime.now(timezone.utc) - at) < timedelta(seconds=30)
    assert stacks.READ_LIMIT == 60


# The command.

def test_the_stacks_alone_the_machine_s_other_checks_not_run(tmp_path, monkeypatch, capsys):
    from brain.commands import health
    _registry(tmp_path, monkeypatch)
    Fake(monkeypatch, up={"docker", "gitnexus"})

    def never(*args, **kw):
        raise AssertionError("not a stack's check")
    for mod in (*health.MACHINE_CHECKS, health.branches, health.graphadapters, health.codeindex):
        monkeypatch.setattr(mod, "health", never)
    assert _json(capsys, "--all")[0] == 0


@pytest.mark.parametrize("argv, err", [
    (["vault"], "--json gives the stacks' states only; vault"),
    (["docker", "code-index", "jsonld"], "code-index, jsonld"),
    (["nope"], "unknown stack(s) nope"),
])
def test_no_document_is_exit_2_and_an_empty_stdout(tmp_path, monkeypatch, capsys, argv, err):
    _registry(tmp_path, monkeypatch)
    Fake(monkeypatch)
    assert cli.main(["health", *argv, "--json"]) == 2
    out = capsys.readouterr()
    assert out.out == "" and err in out.err


def _web(fault: str) -> str:
    return f"bad: {{root: x, stacks: {{web: {{start: [a], health: {{cmd: [b]}}, {fault}}}}}}}\n"


@pytest.mark.parametrize("text, err", [
    ("bad: {root: x, stacks: {web: {start: [a]}}}\n", "no health check"),
    ("bad: {root: x\n", "no document"),                       # not YAML
    ("- bad\n", "not a mapping of projects"),
    (_web("timeout: soon"), "no document"),
    (_web("cwd: [x]"), "no document"),
    (_web("depends_on: 5"), "no document"),
    ("bad: {root: x, stacks: {web: {start: 'a \"b', health: {cmd: [b]}}}}\n", "no document"),
    ("bad: {root: x, stacks: {web: {start: [a], health: {urls: 5}}}}\n", "no document"),
])
def test_a_registry_that_cannot_be_read_gives_no_document(tmp_path, monkeypatch, capsys, text, err):
    """1 always comes with a document: whatever the fault, exit 2, its reason on one line of stderr."""
    _registry(tmp_path, monkeypatch, text=text)
    Fake(monkeypatch)
    assert cli.main(["health", "--all", "--json"]) == 2
    out = capsys.readouterr()
    assert out.out == "" and err in out.err and len(out.err.splitlines()) == 1


def test_no_registry_and_an_unknown_project_give_no_document(tmp_path, monkeypatch, capsys):
    _registry(tmp_path, monkeypatch)
    Fake(monkeypatch)
    assert cli.main(["health", "--project", "nope", "--json"]) == 2
    out = capsys.readouterr()
    assert out.out == "" and "unknown project 'nope'" in out.err
    projects.registry_file().unlink()
    assert cli.main(["health", "--all", "--json"]) == 2   # never « no stack is declared »
    out = capsys.readouterr()
    assert out.out == "" and "no registry" in out.err


def test_the_installed_command_prints_the_document_alone_in_utf_8(tmp_path, brain_home):
    """A process of its own, as a program runs it: stdout parses whole, in UTF-8, nothing written beside it."""
    py = Path(sys.executable).as_posix()
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"lab:\n  root: '{tmp_path.as_posix()}'\n  stacks:\n    web:\n      start: [a]\n"
                   f"      health: {{cmd: ['{py}', -c, 'raise SystemExit(\"refusé\")']}}\n", encoding="utf-8")
    env = dict(os.environ, BRAIN_HOME=str(brain_home), BRAIN_PROJECTS=str(reg), PYTHONIOENCODING="utf-8")
    p = subprocess.run([sys.executable, "-m", "brain", "health", "--all", "--json"], capture_output=True, env=env,
                       cwd=tmp_path, timeout=60)
    assert p.returncode == 1
    doc = json.loads(p.stdout.decode("utf-8"))
    assert doc["stacks"][0]["why"].endswith("exited 1: refusé")
    assert sorted(f.name for f in tmp_path.iterdir() if f != brain_home) == ["projects.yaml"]
