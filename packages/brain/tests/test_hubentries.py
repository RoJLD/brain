"""The hubs' addresses (brain.hubentries, wi-brain-modules-hub-entries): a realisation's entry, a stack's open, and
brain modules --entries, which resolves one through the other and lists what it cannot resolve with its problem."""

import copy
import json

import pytest
from test_modulemap import FORMATS, _lab
from test_modules import REGISTRY

from brain import cli, hubentries, modulemap, modules, schema, stacks

STACKS = """\
  stacks:
    codehub:
      start: [docker, compose, up, -d]
      health: {urls: ['http://localhost:4747/api/health']}
      open: http://localhost:4173
    bare:
      start: [serve]
      health: {cmd: [ping]}
    odd:
      start: [serve]
      health: {cmd: [ping]}
      open: ftp://localhost/page
"""

NO_NAME = "the entry's stack is not a stack's name (lowercase letters, digits, '.', '_' and '-')"


def _module(mid: str, *entries: str, brick: str = "A", what: str = "", state: str = "running", project: str = "lab"):
    """A registry line: a module whose realisations carry ``entries`` ('' for a realisation with none)."""
    rows = ", ".join(f"{{project: {project}, kind: app, state: {state}" + (f", what: {what}" if what else "")
                     + (f", entry: {e}" if e else "") + "}" for e in entries)
    return f"- {{id: {mid}, name: {mid.lower()}-hub, brick: {brick}, phase: V2, status: tree, realized_by: [{rows}]}}\n"


def _brain(tmp_path, monkeypatch, *modules_: str, stacks_: str = STACKS):
    """The project lab with a registry of ``modules_`` after the plain one, and lab's stacks in projects.yaml."""
    lab, store = _lab(tmp_path, monkeypatch, REGISTRY + "".join(modules_))
    (tmp_path / "projects.yaml").write_text(f"lab:\n  root: {lab.as_posix()}\n{stacks_}", encoding="utf-8")
    return lab, store


def _entries(capsys, *args: str) -> list[dict]:
    assert cli.main(["modules", "--entries", "--json", *args]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert set(doc) == {"v", "entries"} and doc["v"] == 1
    return doc["entries"]


def test_an_entry_is_resolved_by_its_stacks_open_or_its_url(tmp_path, monkeypatch, capsys):
    _brain(tmp_path, monkeypatch,
           _module("A6", "{stack: codehub, label: Code hub}", "{url: 'https://kettle.example/'}", what="the kettle"),
           _module("A1", "", "{url: 'http://127.0.0.1:8080/map?x=1#top'}"),
           _module("B9", "{stack: codehub}", brick="B"))
    assert _entries(capsys) == [   # the registry's order (A6 before A1), then the realisations'
        {"module": "A6", "name": "a6-hub", "brick": "A", "project": "lab", "label": "Code hub",
         "url": "http://localhost:4173", "stack": "codehub"},
        {"module": "A6", "name": "a6-hub", "brick": "A", "project": "lab", "label": "the kettle",   # its what
         "url": "https://kettle.example/", "stack": None},
        {"module": "A1", "name": "a1-hub", "brick": "A", "project": "lab", "label": "a1-hub",   # the module's name
         "url": "http://127.0.0.1:8080/map?x=1#top", "stack": None},
        {"module": "B9", "name": "b9-hub", "brick": "B", "project": "lab", "label": "b9-hub",
         "url": "http://localhost:4173", "stack": "codehub"}]
    assert [e["module"] for e in _entries(capsys, "--brick", "A")] == ["A6", "A6", "A1"]
    assert _entries(capsys, "--brick", "K") == []   # a brick with no entry: an empty list
    assert cli.main(["modules", "--entries", "--brick", "B"]) == 0
    assert capsys.readouterr().out == "B9 b9-hub (lab): b9-hub  http://localhost:4173  (stack codehub)\n"


@pytest.mark.parametrize("entry, stack, problem", [
    ("{stack: nowhere}", "nowhere", "stack nowhere is declared by no project of projects.yaml"),
    ("{stack: bare}", "bare", "stack bare (lab) has no open, the URL a person opens"),
    ("{stack: odd}", "odd", "stack odd (lab): open: the URL is not http://127.0.0.1, http://localhost or https://"),
    ("{url: 'http://kettle.example/'}", None,
     "the URL is plain http to another host than 127.0.0.1 or localhost: https:// only"),
    ("{stack: codehub, url: 'https://kettle.example/'}", "codehub",
     "the entry names both a stack and a url: one of them"),
    ("{label: Nowhere}", None, "the entry names neither a stack nor a url"),
    ("{stack: 7}", None, NO_NAME),
    ("{stack: ''}", None, NO_NAME),
    ("{stack: Code Hub}", None, NO_NAME),
    ("{url: 7}", None, "the URL is not a text"),
    ("http://localhost:1", None, "the entry is not a mapping (stack or url, label)"),
    ("null", None, "the entry is not a mapping (stack or url, label)"),
])
def test_an_entry_without_an_address_is_listed_with_its_problem_never_dropped(tmp_path, monkeypatch, capsys, entry,
                                                                              stack, problem):
    _brain(tmp_path, monkeypatch, _module("A1", entry, "{stack: codehub}"))
    bad, good = _entries(capsys)
    assert (bad["url"], bad["stack"], bad["problem"]) == (None, stack, problem)
    assert good["url"] == "http://localhost:4173" and "problem" not in good
    assert cli.main(["modules", "--entries"]) == 0
    assert f"no address: {problem}" in capsys.readouterr().out


@pytest.mark.parametrize("url", [
    "http://127.0.0.1", "http://127.0.0.1:4173/", "http://localhost", "http://localhost:8080/a/b?c=d#e",
    "HTTP://LOCALHOST:1", "https://kettle.example", "https://kettle.example:8443/x", "https://10.0.0.1/",
    "https://[::1]:8443/", "https://kettle.example/@ada"])
def test_the_addresses_a_person_may_be_sent_to(url):
    assert hubentries.url_problem(url) == ""


@pytest.mark.parametrize("url", [
    "ftp://localhost/", "file:///C:/page.html", "javascript:alert(1)", "data:text/html,x", "//localhost/", "localhost",
    "http:localhost", "http://", "https://", "https:///page", "https://:443/",
    "http://kettle.example/", "http://10.0.0.1/", "http://0.0.0.0/", "http://127.0.0.1.kettle.example/",
    "http://localhost.kettle.example/", "http://localhost./", "http://127.1/", "http://[::1]/",
    "http://ada@localhost/", "https://ada:pass@kettle.example/", "http://localhost@kettle.example/",  # invented, gitleaks:allow
    "http://localhost:80@kettle.example/", "https://@kettle.example/", "http://localhost\\@kettle.example/",  # gitleaks:allow
    "http://localhost:port/", "http://localhost:99999/", "https://[::1/", "https://kettle.example/a b",
    "https://kettle.example/\n", "\thttps://kettle.example/", 'https://kettle.example/"x', "https://kettle.example/<x>",
    "https://k\u0435ttle.example/", "", None, 7, ["https://kettle.example/"]])
def test_the_addresses_refused(url):
    why = hubentries.url_problem(url)
    assert why and "\n" not in why


def test_a_refusal_never_repeats_the_url_it_refuses(tmp_path, monkeypatch, capsys):
    secret = "https://ada:hunter2@kettle.example/"   # invented, gitleaks:allow
    lab, store = _brain(tmp_path, monkeypatch, _module("A1", f"{{url: '{secret}'}}", "{stack: odd}"),
                        stacks_=STACKS.replace("ftp://localhost/page", secret))
    assert all("credentials" in e["problem"] and e["url"] is None for e in _entries(capsys))
    assert cli.main(["modules", "--entries"]) == 0
    said = capsys.readouterr().out + "\n".join(modulemap.problems(store, lab) + hubentries.open_problems(lab))
    assert said.count("credentials") == 4 and "hunter2" not in said and "ada" not in said
    (store / "modules.yaml").write_text(REGISTRY + _module("A1", f"{{stack: '{secret}'}}"), encoding="utf-8")
    entry, = _entries(capsys)   # a URL under the wrong key is no stack's name: refused, its value not repeated
    assert (entry["url"], entry["stack"], entry["problem"]) == (None, None, NO_NAME)
    assert modulemap.problems(store, lab) == [f"A1.realized_by[0] (lab): entry: {NO_NAME}"]


def test_a_module_named_by_a_number_is_called_by_its_name(tmp_path, monkeypatch, capsys):
    _brain(tmp_path, monkeypatch, _module("A1", "{stack: codehub}").replace("a1-hub", "2048"))
    entry, = _entries(capsys)
    assert (entry["name"], entry["label"]) == ("2048", "2048")


def test_a_retired_realisations_page_is_not_listed(tmp_path, monkeypatch, capsys):
    _brain(tmp_path, monkeypatch, _module("A1", "{stack: codehub}", state="retired"),
           _module("A2", "{stack: codehub}", state="planned"))
    assert [e["module"] for e in _entries(capsys)] == ["A2"]


def test_a_stacks_registry_that_does_not_load_is_each_stack_entrys_problem(tmp_path, monkeypatch, capsys):
    _brain(tmp_path, monkeypatch, _module("A1", "{stack: codehub}", "{url: 'https://kettle.example/'}"),
           stacks_="  stacks: {codehub: {start: [a]}}\n")
    broken, by_url = _entries(capsys)
    assert broken["url"] is None and broken["stack"] == "codehub"
    assert broken["problem"] == ("stack codehub: the stacks do not load: stack 'codehub' (lab): no health check "
                                 "(health.urls or health.cmd)")
    assert by_url["url"] == "https://kettle.example/"   # an address of its own needs no stack


def test_an_unknown_stack_names_the_projects_whose_stacks_this_machine_does_not_hold(tmp_path, monkeypatch, capsys):
    _brain(tmp_path, monkeypatch, _module("A1", "{stack: faraway}"))
    with (tmp_path / "projects.yaml").open("a", encoding="utf-8") as f:
        f.write(f"cluster:\n  root: {(tmp_path / 'absent').as_posix()}\n  stacks: stacks.yaml\n")
    assert _entries(capsys)[0]["problem"] == ("stack faraway is declared by no project of projects.yaml read here "
                                              "(not on this machine: cluster)")


def test_entries_runs_alone_and_a_brick_is_one_of_the_registrys(tmp_path, monkeypatch, capsys):
    _brain(tmp_path, monkeypatch, _module("A1", "{stack: codehub}"))
    for other in (["--check"], ["--diff"], ["--personas"], ["--write"]):
        with pytest.raises(SystemExit, match="--entries runs alone"):
            cli.main(["modules", "--entries", *other])
    with pytest.raises(SystemExit, match="--brick goes with --entries"):
        cli.main(["modules", "--brick", "A"])
    with pytest.raises(SystemExit, match=r"no module of brick 'a' in modules.yaml \(bricks: A, K, M, P\)"):
        cli.main(["modules", "--entries", "--brick", "a"])   # a typo is never an empty menu
    assert capsys.readouterr().out == ""


def test_a_store_that_reads_anothers_registry_lists_its_entries(tmp_path, monkeypatch, capsys):
    from test_modules import _programme
    _, _, prog_store, _ = _programme(tmp_path, monkeypatch, "prog")
    with (prog_store / "modules.yaml").open("a", encoding="utf-8") as f:
        f.write(_module("A1", "{url: 'https://kettle.example/'}", project="prog"))
    assert [(e["module"], e["project"], e["url"]) for e in _entries(capsys)] == [
        ("A1", "prog", "https://kettle.example/")]


# --- the other forms of brain modules, and the checks ---

def test_brain_modules_without_entries_never_reads_the_stacks(tmp_path, monkeypatch, capsys):
    _brain(tmp_path, monkeypatch, _module("A1", "{stack: nowhere}", "{stack: codehub}"))

    def never(*_a, **_k):
        raise AssertionError("the stacks were read")
    monkeypatch.setattr(stacks, "load", never)
    monkeypatch.setattr(hubentries, "document", never)
    assert cli.main(["modules"]) == 0 and cli.main(["modules", "--json"]) == 0 and cli.main(["modules", "--write"]) == 0
    assert cli.main(["modules", "--check"]) == 1   # wi-bare, as before: an unknown stack is --entries' to say
    assert "nowhere" not in capsys.readouterr().out.split("warning:")[-1].splitlines()[0]


def test_check_refuses_an_entry_wrong_by_itself(tmp_path, monkeypatch):
    lab, store = _brain(tmp_path, monkeypatch, _module(
        "A1", "{stack: nowhere}", "{url: 'http://kettle.example/'}", "{stack: codehub, url: 'https://kettle.example/'}",
        "{label: Nowhere}", "{url: 7}", "https://kettle.example/", "{stack: ''}"))
    assert modulemap.problems(store, lab) == [
        "A1.realized_by[4].entry.url: expected string, got int",
        "A1.realized_by[5].entry: expected object, got str",
        "A1.realized_by[6].entry.stack: shorter than 1",
        "A1.realized_by[1] (lab): entry: the URL is plain http to another host than 127.0.0.1 or localhost: "
        "https:// only",
        "A1.realized_by[2] (lab): entry: the entry names both a stack and a url: one of them",
        "A1.realized_by[3] (lab): entry: the entry names neither a stack nor a url"]


def test_check_all_refuses_a_stacks_open_and_the_stack_still_loads(tmp_path, monkeypatch, capsys):
    lab, _ = _brain(tmp_path, monkeypatch)
    reg = stacks.load(lab)
    assert (reg["codehub"].open, reg["bare"].open, reg["odd"].open) == (
        "http://localhost:4173", None, "ftp://localhost/page")   # a bad page never keeps a stack from starting
    want = "stack 'odd' (lab): open: the URL is not http://127.0.0.1, http://localhost or https://"
    assert hubentries.open_problems(lab) == [want]
    cli.main(["check", "--all"])
    assert f"stacks: {want}" in capsys.readouterr().out
    (tmp_path / "projects.yaml").write_text("lab: {root: x, stacks: {a: {start: [a]}}}\n", encoding="utf-8")
    assert hubentries.open_problems(lab) == []   # the stacks' own check says it


# --- across versions ---

def test_a_registry_an_older_engine_wrote_has_no_entry(tmp_path, monkeypatch, capsys):
    lab, store = _lab(tmp_path, monkeypatch, FORMATS.joinpath("older.yaml").read_text(encoding="utf-8"))
    assert _entries(capsys) == [] and modulemap.problems(store, lab) == []
    assert cli.main(["modules", "--entries"]) == 0
    assert "no entry: no realisation of the registry names its page" in capsys.readouterr().out


def test_an_entrys_unknown_key_is_a_newer_brains(tmp_path, monkeypatch, capsys):
    lab, store = _brain(tmp_path, monkeypatch, _module("A1", "{stack: codehub, icon: graph}"))
    assert modulemap.problems(store, lab) == ["A1.realized_by[0].entry: unknown field 'icon'"]   # strict, as in CI
    monkeypatch.setenv("BRAIN_STRICT", "0")
    assert modulemap.problems(store, lab) == []   # a note, the key kept
    assert _entries(capsys)[0]["url"] == "http://localhost:4173"   # and the entry is read without it


def test_what_the_engine_before_these_keys_does_with_them(tmp_path, monkeypatch, capsys):
    """The last release's reader, given the new keys: an entry is a realisation's unknown key (a note, an error in
    strict mode), a stack's open refuses the whole stacks registry: the values land once every machine runs this."""
    lab, store = _brain(tmp_path, monkeypatch, _module("A1", "{stack: codehub}"))
    before = copy.deepcopy(schema.load("modules"))
    del before["$defs"]["entry"], before["$defs"]["realisation"]["properties"]["entry"]
    monkeypatch.setattr(schema, "load", lambda kind: before)
    assert modulemap.problems(store, lab) == ["A1.realized_by[0]: unknown field 'entry'"]
    monkeypatch.setenv("BRAIN_STRICT", "0")
    assert modulemap.problems(store, lab) == []
    assert modules.registry(store, lab)[-1]["realized_by"][0]["entry"] == {"stack": "codehub"}
    monkeypatch.setattr(stacks, "KEYS", stacks.KEYS - {"open"})
    with pytest.raises(stacks.StackError, match=r"stack 'codehub' \(lab\): unknown key\(s\) open"):
        stacks.load(lab)


def test_the_documents_keys_are_the_contracts(tmp_path, monkeypatch, capsys):
    from brain import contracts
    _brain(tmp_path, monkeypatch, _module("A1", "{stack: codehub}", "{stack: nowhere}"))
    good, bad = _entries(capsys)
    assert tuple(good) == hubentries.KEYS["entry"]
    assert tuple(bad) == hubentries.KEYS["entry"] + hubentries.KEYS["unresolved"]
    c = contracts.by_id()["modules-entries"]
    assert (c.kind, c.version()) == ("output", 1) and c.surface()["entry"] == list(hubentries.KEYS["entry"])
    assert "open" in contracts.by_id()["stacks"].surface()["KEYS"]
