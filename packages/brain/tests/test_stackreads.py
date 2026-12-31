"""One project's ``stacks:`` that cannot be read (wi-brain-alerts-one-bad-stacks-file): the others' stacks and the code
index are read all the same, and the project has an alert of its own that says it."""

import pytest
from brain import alerts, cbm, codeindex, projects, stackreads, stacks, status
from test_alerts_unread import PROBES, _keys, _open, _project, _resolved, clock, machine, phone  # noqa: F401 (the fixtures)
from test_notify import ENV

WEB = """web:
  start: [run]
  health: {cmd: [ok]}
  watch: true
"""
DB = WEB.replace("web:", "db:")
INDEXER = """gitnexus:
  start: [run]
  health: {cmd: [ok]}
  index: {api: 'http://127.0.0.1:1', container: gitnexus}
"""
OWN = "stacks:unreadable"
BAD = {"not YAML": "web: [\n", "not a mapping": "- web\n", "an unknown key": DB + "  colour: red\n",
       "a value of another type": DB + "  timeout: soon\n", "a folder that is a number": DB + "  cwd: 5\n",
       "gone": None}


@pytest.fixture
def two(tmp_path, monkeypatch):
    """The projects ``demo`` and ``site``, each with a stacks file: ``two(demo, site)`` writes them (None: no file)
    and gives the registry; every stack is in the state of ``two.state``."""
    site = tmp_path / "site"
    site.mkdir()
    _project(tmp_path, monkeypatch, more=f"site:\n  root: {site.as_posix()}\n  stacks: stacks.yaml\n"
             "  notify: {levels: {info: [ntfy], warn: [ntfy], error: [ntfy]}}\n")
    f = tmp_path / "projects.yaml"
    text = f.read_text(encoding="utf-8").replace("demo:\n", "demo:\n  stacks: stacks.yaml\n", 1)
    f.write_text(text, encoding="utf-8")
    monkeypatch.setattr(status, "_probes", PROBES)
    monkeypatch.setattr(cbm, "installed", lambda *a: True)

    def write(demo, other):
        for folder, body in ((tmp_path / "demo", demo), (site, other)):
            g = folder / "stacks.yaml"
            g.unlink(missing_ok=True) if body is None else g.write_text(body, encoding="utf-8")
        return projects.load()
    write.state = {}
    monkeypatch.setattr(stacks, "state", lambda s, *a: write.state.get(s.name, ("OK", "")))
    return write


def _pass(reg):
    data = alerts.run(list(reg.values()))
    docs = {d["project"]: d for d in data["projects"]}
    return docs, alerts.notify_pass(data, reg, env=ENV)


@pytest.mark.parametrize("bad", BAD.values(), ids=BAD)
def test_the_stacks_of_the_others_ring_while_one_file_cannot_be_read(two, bad):
    reg = two(WEB, bad)
    two.state["web"] = ("DOWN", "refused")
    docs, lines = _pass(reg)
    assert "demo: error stack:web: delivered" in lines and "stack" not in docs["demo"]["unread"]
    assert f"site: warn {OWN}: delivered" in lines and _keys(docs["site"]) == {OWN} and "stack" in docs["site"]["unread"]
    assert _pass(reg)[1][:2] == ["demo: 1 open, 0 new, risen or retried, 0 resolved",
                                 "site: 1 open, 0 new, risen or retried, 0 resolved"]
    two.state.clear()
    assert _resolved(_pass(reg)[1]) == {"stack:web"}   # and close
    docs, lines = _pass(two(WEB, DB))
    assert _resolved(lines) == {OWN} and docs["site"]["alerts"] == [] and "unread" not in docs["site"]


@pytest.mark.parametrize("bad", BAD.values(), ids=BAD)
def test_the_reason_is_the_one_every_other_command_gives(two, bad):
    two(WEB, bad)
    with pytest.raises((stacks.StackError, ValueError, TypeError)) as exc:
        stacks.load()
    reg = stackreads.load()
    assert set(reg) == {"web"} and list(reg.bad) == ["site"] and str(exc.value) in reg.bad["site"]
    assert reg.bad["site"] == str(exc.value) or not isinstance(exc.value, stacks.StackError)


def test_a_project_cloned_elsewhere_is_left_out_not_told_wrong(two, tmp_path):
    f = tmp_path / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8") + "away:\n  root: ./away\n  stacks: stacks.yaml\n", encoding="utf-8")
    two(WEB, "db: [\n")
    assert list(stackreads.load().bad) == ["site"]


def test_every_file_that_can_be_read_gives_what_the_stacks_loader_gives(two):
    two(WEB + "  depends_on: [db]\n", DB)
    reg = stackreads.load()
    assert reg == stacks.load() and reg.bad == {} and list(reg) == ["web", "db"]


def test_the_alerts_of_the_file_that_cannot_be_read_stay_until_it_can(two):
    two.state["db"] = ("DOWN", "refused")
    assert _keys(_pass(two(WEB, DB))[0]["site"]) == {"stack:db"}
    docs, lines = _pass(two(WEB, "db: [\n"))
    assert _keys(docs["site"]) == {"stack:db", OWN} and _resolved(lines) == set()
    two.state.clear()
    assert _resolved(_pass(two(WEB, DB))[1]) == {"stack:db", OWN}


def test_a_name_two_projects_declare_is_neither_s_and_both_are_told(two):
    """Which of the two is meant, no one can tell: judged by the wrong one, an alert would close."""
    two.state["web"] = ("DOWN", "refused")
    assert _keys(_pass(two(WEB, DB))[0]["demo"]) == {"stack:web"}
    two.state.clear()
    docs, lines = _pass(two(WEB, DB + WEB))
    assert _keys(docs["demo"]) == {"stack:web", OWN} and _keys(docs["site"]) == {OWN} and _resolved(lines) == set()
    assert all("'web' is declared by demo and site" in docs[p]["unread"]["stack"] for p in docs)
    assert set(stackreads.load()) == set()


def test_the_code_index_is_read_when_a_file_that_was_read_declares_it(two, monkeypatch):
    monkeypatch.setattr(status, "code_index_of", lambda p, ix, *rest: [
        {"repo": p.name, "state": "MISSING", "why": ix.stack.name}])
    monkeypatch.setattr(codeindex, "load", _with_a_repo(codeindex.load))
    docs, _ = _pass(two(INDEXER, "db: [\n"))
    assert _keys(docs["demo"]) == {"code-index:demo"}
    docs, lines = _pass(two("db: [\n", INDEXER))
    assert _keys(docs["demo"]) == {"code-index:demo", OWN} and _keys(docs["site"]) == {"code-index:site"}
    docs, lines = _pass(two(WEB, INDEXER + "  colour: red\n"))   # the indexing stack may be the one that is not read
    assert all("colour" in docs[p]["unread"]["code-index"] for p in docs) and _resolved(lines) == {OWN}
    assert _open(projects.load()["demo"]) == {"code-index:demo"}


def _with_a_repo(real):
    def load(root=None, opt_in=False, reg=None):
        ix, _ = real(root, opt_in, reg)
        return ix, {"demo": codeindex.Repo("demo", "demo", projects.get("demo").root, "")}
    return load


def test_a_stack_outside_the_profile_while_a_file_is_not_read_keeps_its_alert(two, monkeypatch):
    """It may be in the profile for a stack of that file, which needs it."""
    api = WEB.replace("web:", "api:")
    two.state.update(web=("DOWN", "refused"), api=("DOWN", "refused"))
    _pass(two(WEB + api, DB))
    two.state.update(web=("OFF", "outside this machine's profile"), api=("OK", ""))
    docs, lines = _pass(two(WEB + api, "db: [\n"))
    assert _keys(docs["demo"]) == {"stack:web"} and _resolved(lines) == {"stack:api"}
    assert _resolved(_pass(two(WEB + api, DB))[1]) == {"stack:web", OWN}


def test_a_stack_outside_the_profile_while_a_file_is_not_read_is_said(two):
    two.state["web"] = ("OFF", "outside this machine's profile")
    docs, _ = _pass(two(WEB, "db: [\n"))
    assert "web: OFF, but another project's stacks are not read" in docs["demo"]["unread"]["stack"]
    assert "unread" not in _pass(two(WEB, DB))[0]["demo"]   # by choice, and every file read


def test_the_level_of_the_stacks_is_the_one_of_this_alert_too(two, tmp_path):
    f = tmp_path / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8") + "  alerts: {levels: {stack: critical}}\n", encoding="utf-8")
    docs, _ = _pass(two(WEB, None))
    assert [(a["key"], a["level"]) for a in docs["site"]["alerts"]] == [(OWN, "critical")]


def test_brain_status_shows_the_others_stacks_and_whose_file_is_wrong(two):
    reg = two(WEB, "db: [\n")
    stack_reg, index = PROBES(None, False)
    demo, site = (status.probed(p, stack_reg, index)["stacks"] for p in reg.values())
    assert demo == [{"name": "web", "state": "OK", "why": ""}] and "project site: stacks file" in site["error"]


def test_a_registry_that_does_not_load_is_no_project_s_mistake(two, monkeypatch):
    two(WEB, DB)

    def broken(root=None):
        raise stacks.StackError("the registry")
    monkeypatch.setattr(projects, "load", broken)
    with pytest.raises(stacks.StackError):
        stackreads.load()
