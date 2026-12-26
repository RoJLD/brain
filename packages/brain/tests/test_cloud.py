"""brain cloud (wi-brain-claude-projects-sync): the Claude projects of the courier's branch, whether one can be closed,
and the sentences that close it on one account and resume it on another."""

import json

import pytest
from brain import cloud
from test_courier import BRANCH, _cli, fleet  # noqa: F401 - the fixture
from test_msg import _git

LAYOUT = {"v": 1, "threads": "fils", "done": "fini", "none": "rien",
          "fields": {"updated": "Mis à jour", "state": "État", "waits": "Attend Ada"},
          "sentences": {"start": "Lance {project}.", "close": "Ferme {project}.", "resume": "Reprends {project}."}}
CHECKED = "2026-12-26T10:00:00Z"


def note(title="Semis", state="en cours", waits="rien", at="2026-12-26 09:00"):
    return f"# {title}\n\n- **Mis à jour** : {at} UTC\n- **État** : {state}\n- **Attend Ada** : {waits}\n"


PAGES = {"reprise.md": note("Reprendre"), "fils/semis.md": note(waits="les graines"),
         "fils/serre.md": note("Serre", "fini", "un reste")}


def closing(state="ready", missing=(), at=CHECKED, v=1):
    return json.dumps({"v": v, "state": state, "at": at, "threads": 2, "missing": list(missing),
                       "checked": {f: cloud.digest(t.encode()) for f, t in PAGES.items()}})


def put(fleet, files: dict):
    work = fleet.tmp / "project"
    if not work.exists():
        _git("init", "--quiet", "-b", BRANCH, str(work))
        _git("remote", "add", "origin", str(fleet.remote), cwd=work)
    for name, content in files.items():
        f = work / "projets" / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8", newline="\n")
    _git("add", "-A", cwd=work)
    _git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--quiet", "-m", "x", cwd=work)
    _git("push", "--quiet", "origin", f"HEAD:refs/heads/{BRANCH}", cwd=work)


@pytest.fixture
def garden(fleet):
    fleet.config["coordination"]["courier"]["projects"] = "projets"
    fleet.save()
    put(fleet, {"format.json": LAYOUT, **{f"potager/{f}": t for f, t in PAGES.items()}})
    with fleet.on("alpha"):
        yield fleet


def test_the_projects_and_what_waits(garden):
    rc, out, _ = _cli("cloud", "--fetch")
    assert rc == 0 and out.strip() == "potager: 1 open, 1 waiting for you, 1 done; not asked to close"
    rc, out, _ = _cli("cloud", "show", "potager")
    assert "semis [en cours]" in out and "waits for you: les graines" in out and "un reste" not in out
    rc, _, err = _cli("cloud", "show", "verger")
    assert rc == 2 and "known: potager" in err


def test_a_project_closes_only_on_its_own_word_and_only_while_nothing_changed(garden):
    rc, out, _ = _cli("cloud", "close", "potager")
    assert rc == 0 and "Do not close it yet" in out and "Ferme potager." in out and "potager: 1 open" in out
    put(garden, {"potager/closing.json": closing("closing", ["fichiers.md : absent"])})
    out = _cli("cloud", "close", "potager")[1]
    assert "missing: fichiers.md : absent" in out and "Do not close it yet" in out
    put(garden, {"potager/closing.json": closing()})
    out = _cli("cloud", "close", "potager")[1]
    assert "READY TO CLOSE" in out and "Ferme" not in out
    assert json.loads(_cli("cloud", "close", "potager", "--json")[1])["projects"][0]["ready"] is True
    for name in ("fils/semis.md", "reprise.md", "fils/neuf.md"):   # whatever date the page gives itself
        put(garden, {f"potager/{name}": note("Autre")})
        out = _cli("cloud", "close", "potager")[1]
        assert f"changed since: {name}" in out and "Do not close it yet" in out
        if name in PAGES:
            put(garden, {f"potager/{name}": PAGES[name]})


def test_a_project_that_keeps_nothing_starts_first(garden):
    rc, out, _ = _cli("cloud", "close", "verger")
    assert rc == 0 and "Lance verger." in out and "Ferme" not in out
    rc, _, err = _cli("cloud", "close", "../x")
    assert rc == 2 and "lower case" in err


def test_resuming_gives_the_sentence_and_says_what_was_not_saved(garden):
    out = _cli("cloud", "resume", "potager")[1]
    assert "Reprends potager." in out and "keep it" in out
    put(garden, {"potager/closing.json": closing()})
    out = _cli("cloud", "resume", "potager")[1]
    assert "Reprends potager." in out and "keep it" not in out
    put(garden, {"potager/closing.json": closing("resumed")})
    assert "resumed" in _cli("cloud", "--fetch")[1]


def test_an_old_reading_never_says_ready_to_close(garden):
    put(garden, {"potager/closing.json": closing()})
    _cli("cloud", "--fetch")
    garden.remote.rename(garden.tmp / "gone")
    rc, out, err = _cli("cloud", "close", "potager")
    assert rc == 0 and "READY" not in out and "not proof enough" in out and "could not be read" in err
    got = json.loads(_cli("cloud", "close", "potager", "--json")[1])
    assert got["projects"][0]["ready"] is False and got["error"]


@pytest.mark.parametrize("raw", ["{", "[]", closing(v=2), closing("done"), closing(at="soon"),
                                 json.dumps({"v": 1, "state": "ready", "at": CHECKED, "missing": []})])
def test_a_record_it_cannot_read_is_never_ready(garden, raw):
    put(garden, {"potager/closing.json": raw})
    out = _cli("cloud", "close", "potager")[1]
    assert "cannot be read" in out and "Do not close it yet" in out


@pytest.mark.parametrize("change", [{"v": 2}, {"fields": {}}, {"sentences": {**LAYOUT["sentences"], "close": "Ferme."}},
                                    {"sentences": {**LAYOUT["sentences"], "close": "\x1b[2J{project}"}},
                                    {"threads": "../x"}])
def test_a_layout_it_cannot_read_is_said(garden, change):
    put(garden, {"format.json": {**LAYOUT, **change}})
    rc, out, err = _cli("cloud", "--fetch")
    assert rc == 2 and not out and "format.json" in err


def test_a_text_of_the_branch_cannot_act_on_the_terminal(garden):
    put(garden, {"potager/fils/semis.md": note(waits="\x1b[2Jles graines")})
    out = _cli("cloud", "show", "potager", "--fetch")[1]
    assert "\x1b" not in out and "[U+001B]" in out


def test_nothing_is_read_until_declared(fleet):
    with fleet.on("alpha"):
        rc, _, err = _cli("cloud")
        assert rc == 2 and "coordination.courier" in err
        fleet.config["coordination"]["courier"]["projects"] = "projets"
        fleet.save()
        rc, _, err = _cli("cloud")
        assert rc == 2 and "--fetch" in err


def test_the_command_writes_nothing_to_the_branch(garden):
    before = _git("rev-parse", BRANCH, cwd=garden.remote).stdout
    for args in (["--fetch"], ["show", "potager"], ["close", "potager"], ["resume", "potager"]):
        assert _cli("cloud", *args)[0] == 0
    assert _git("rev-parse", BRANCH, cwd=garden.remote).stdout == before
