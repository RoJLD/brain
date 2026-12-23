"""The personal graph's ids and ADR titles a public repo refuses (wi-brain-public-private-ids, brain.privateids): the
``graph`` check of brain check --public and of the public commit guard."""

import json
import re

import pytest
from brain import cli, config, guards, privateids, public
from conftest import run_git

MINE = """\
- {id: wi-mine-task, type: WorkItem, status: todo, title: "A task of the engine"}
- {id: feat-mine-thing, type: Feature, status: have, title: "A feature of the engine"}
- {id: adr-2026-03-04-sovereign-choice, type: ADR, status: active, title: "Les choix souverains du moteur public"}
- {id: adr-2026-03-05-ok, type: ADR, status: active, title: "Too short"}
- {id: ddr-2026-03-05-which-host, type: DDR, status: answered, title: "Which host"}
"""
LAB = """\
- {id: wi-lab-secret-plan, type: WorkItem, status: todo, title: "The lab's plan"}
- {id: ms-lab-launch, type: Milestone, status: pending, title: "Launch"}
"""


def _store(root, nodes):
    (root / "notes" / "graph" / "nodes").mkdir(parents=True)
    (root / "notes" / "graph" / "schema.yaml").write_text("owner: Ada\nnode_types: [WorkItem]\n", encoding="utf-8")
    (root / "notes" / "graph" / "nodes" / "work.yaml").write_text(nodes, encoding="utf-8")


@pytest.fixture
def pub(tmp_path, monkeypatch, make_repo):
    """Ada's brain (its project mine, whose repos are the brain and the public engine, and a project lab) and a clean
    checkout of the public repo acme/engine."""
    brain, lab = tmp_path / "ada-brain", tmp_path / "lab"
    _store(brain, MINE)
    _store(lab, LAB)
    (brain / "projects.yaml").write_text(
        f"mine: {{root: ., repos: [., ../engine]}}\nlab: {{root: {lab.as_posix()}}}\n", encoding="utf-8")
    (brain / config.FILE).write_text(json.dumps(
        {"v": 1, "identity": {"owner": "Ada"},
         "public": {"repos": ["acme/engine"], "derive": [],   # the graph check alone (brain.denylist apart)
                    "allow": {"docs/history.md": "the history quotes the decisions on purpose"}}}),
        encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(brain / config.FILE))
    monkeypatch.setenv("BRAIN_PROJECTS", str(brain / "projects.yaml"))
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setattr(guards, "gitleaks", lambda repo: None)
    repo = make_repo("engine", {"README.md": "# engine\n\nIts items: wi-mine-task, feat-mine-thing.\n"})
    run_git(repo, "remote", "add", "origin", "https://github.com/acme/engine.git")
    return repo




def test_the_index_holds_decisions_everywhere_and_other_projects_ids(pub):
    idx = privateids.index((pub.parent / "ada-brain"), "acme/engine")
    assert idx.own == ["mine"]   # its repo ../engine is named as the public repo
    assert set(idx.ids) == {"adr-2026-03-04-sovereign-choice", "adr-2026-03-05-ok", "ddr-2026-03-05-which-host",
                            "wi-lab-secret-plan"}   # ms-lab-launch: not a shape of the list
    assert idx.titles == {6: {("les", "choix", "souverains", "du", "moteur", "public"): "adr-2026-03-04-sovereign-choice"}}
    # another public repo has no own project: every id of the shapes is refused
    assert "wi-mine-task" in privateids.index((pub.parent / "ada-brain"), "acme/other").ids


@pytest.mark.parametrize("line, what", [
    ("See wi-lab-secret-plan.", "the private id wi-lab-secret-plan (lab:notes/graph, not this repo's project)"),
    ("(adr-2026-03-04-sovereign-choice)", "the private ADR adr-2026-03-04-sovereign-choice (mine:notes/graph)"),
    ("ddr-2026-03-05-which-host answered", "the private DDR ddr-2026-03-05-which-host (mine:notes/graph)"),
    ('ADR "LES CHOIX — souverains du moteur public":', "the title of the private ADR adr-2026-03-04-sovereign-choice"),
])
def test_a_line_with_a_private_id_or_title_is_refused(pub, line, what):
    idx = privateids.index((pub.parent / "ada-brain"), "acme/engine")
    assert privateids.find(line, idx) == [what]


def test_an_id_with_a_files_extension_is_the_id(pub):
    idx = privateids.index((pub.parent / "ada-brain"), "acme/engine")
    assert privateids.find("see ../decisions/adr-2026-03-04-sovereign-choice.md", idx) == [
        "the private ADR adr-2026-03-04-sovereign-choice (mine:notes/graph)"]
    assert privateids.find("changes/wi-lab-secret-plan.v2.md", idx)


def test_the_index_is_read_once_until_a_nodes_file_changes(pub):
    brain = pub.parent / "ada-brain"
    first = privateids.index(brain, "acme/engine")
    assert privateids.index(brain, "acme/engine") is first
    f = brain / "notes" / "graph" / "nodes" / "work.yaml"
    f.write_text(f.read_text(encoding="utf-8") + "- {id: wi-mine-new, type: WorkItem, status: todo, title: N}\n",
                 encoding="utf-8")
    assert privateids.index(brain, "acme/engine") is not first


def test_a_caller_without_the_public_repo_checks_no_graph_id(pub):
    """A render (brain features, brain reference, the README check) or a PR body (the merge gate) is checked
    without its repo: no graph id, since which ids are its own depends on the repo."""
    from brain import features
    cfg = config.load()
    assert public.rules(cfg).graph is None and public.rules(cfg, "acme/other").graph is None
    assert public.rules(cfg, "acme/engine").graph is not None
    assert features.denied_lines("- **Thing** `feat-mine-thing` see wi-lab-secret-plan\n", cfg) == []


def test_the_engine_side_takes_the_engines_repo(pub):
    cfg = config.load()
    cfg.data["public"]["repos"] = ["acme/docs", "acme/engine"]
    cfg.data["engine"] = {"repo": "acme/engine"}
    assert public.engine_repo(cfg) == "acme/engine"
    cfg.data["engine"] = {}
    assert public.engine_repo(cfg) == "acme/docs"


@pytest.mark.parametrize("line", ["wi-mine-task and feat-mine-thing", "adr-2026-01-01-x, an invented id",
                                  "wi-lab-secret-planner", "Les choix souverains du moteur", "Too short"])
def test_the_own_projects_ids_and_invented_ids_pass(pub, line):
    assert privateids.find(line, privateids.index((pub.parent / "ada-brain"), "acme/engine")) == []


def test_brain_check_public_refuses_them_with_its_history(pub, make_repo, capsys):
    assert cli.main(["check", "--public", "--repo", str(pub)]) == 0
    assert "domain 0, graph 0" in capsys.readouterr().out
    (pub / "docs").mkdir()
    (pub / "docs" / "history.md").write_text("adr-2026-03-04-sovereign-choice\n", encoding="utf-8")
    make_repo.commit(pub, {"src/x.py": "# wi-lab-secret-plan\n"}, msg="Fix ddr-2026-03-05-which-host")
    assert cli.main(["check", "--public", "--repo", str(pub), "--history"]) == 1
    out = capsys.readouterr().out
    assert "src/x.py:1: graph: the private id wi-lab-secret-plan" in out
    assert "<message>:1: graph: the private DDR ddr-2026-03-05-which-host" in out
    assert "history.md" not in out   # public.allow excepts it


def test_the_commit_guard_refuses_them(pub):
    (pub / "notes.md").write_text("As decided in adr-2026-03-04-sovereign-choice.\n", encoding="utf-8")
    p = {"tool_name": "Bash", "tool_input": {"command": 'git add notes.md && git commit -m "notes"'}, "cwd": str(pub)}
    (reason,) = [r for g, _, r, _ in guards.refusals(p) if g == "public"]
    assert "notes.md:1: graph: the private ADR adr-2026-03-04-sovereign-choice" in reason
    (pub / "notes.md").write_text("As decided in wi-mine-task.\n", encoding="utf-8")
    assert not [r for g, _, r, _ in guards.refusals(p) if g == "public"]


def test_a_store_or_registry_that_cannot_be_read_is_said(pub):
    (pub.parent / "lab" / "notes" / "graph" / "nodes" / "work.yaml").write_text("- {id: [\n", encoding="utf-8")
    idx = privateids.index((pub.parent / "ada-brain"), "acme/engine")
    assert idx.errors == ["the ids of lab:notes/graph are not checked: " + idx.errors[0].rsplit(": ", 1)[1]]
    assert "wi-lab-secret-plan" not in idx.ids and "adr-2026-03-04-sovereign-choice" in idx.ids
    data = public.check(pub, config.load())
    assert any("lab:notes/graph are not checked" in n for n in data["notes"])


def test_a_brain_without_a_public_repo_reads_no_graph(pub):
    cfg = config.load()
    cfg.data["public"]["repos"] = []
    assert public.rules(cfg, "acme/engine").graph is None


LEDGER = """\
- {id: wi-ledger-import, type: WorkItem, status: todo, title: "Import the statements"}
- {id: adr-2026-03-06-ledger-keeps-its-brain-public, type: ADR, status: active,
   title: "The ledger keeps its brain in its public repo"}
- {id: ddr-2026-03-06-ledger-scope, type: DDR, status: answered, title: "The ledger's scope"}
"""


@pytest.fixture
def ledger(pub, make_repo):
    """A public brain (wi-brain-public-check-own-ids): the project ledger, whose root is a checkout of the public repo
    acme/ledger with its store inside it, beside Ada's private brain that decides for the engine."""
    brain = pub.parent / "ada-brain"
    repo = make_repo("ledger", {"README.md": "# ledger\n"})
    _store(repo, LEDGER)
    make_repo.commit(repo, msg="its store")
    run_git(repo, "remote", "add", "origin", "https://github.com/acme/ledger.git")
    reg = brain / "projects.yaml"
    reg.write_text(reg.read_text(encoding="utf-8") + f"ledger: {{root: {repo.as_posix()}}}\n", encoding="utf-8")
    data = json.loads((brain / config.FILE).read_text(encoding="utf-8"))
    data["public"]["repos"].append("acme/ledger")
    (brain / config.FILE).write_text(json.dumps(data), encoding="utf-8")
    return repo


def test_a_published_stores_decisions_pass_in_its_own_repo(ledger, pub):
    """Its ADRs, DDRs and their titles are public already: they pass in acme/ledger, and its items too (an own
    project's); the engine's decisions, held by the private brain's store, are still refused there, and the ledger's
    own decisions are refused in another public repo."""
    brain = pub.parent / "ada-brain"
    idx = privateids.index(brain, "acme/ledger")
    assert idx.own == ["ledger"] and idx.published == ["ledger:notes/graph"]
    for line in ("adr-2026-03-06-ledger-keeps-its-brain-public", "evidence: ddr-2026-03-06-ledger-scope",
                 "The ledger keeps its brain in its public repo", "wi-ledger-import"):
        assert privateids.find(line, idx) == [], line
    assert privateids.find("adr-2026-03-04-sovereign-choice", idx) == [
        "the private ADR adr-2026-03-04-sovereign-choice (mine:notes/graph)"]
    other = privateids.index(brain, "acme/engine")
    assert other.published == [] and privateids.find("ddr-2026-03-06-ledger-scope", other) == [
        "the private DDR ddr-2026-03-06-ledger-scope (ledger:notes/graph)"]


def test_an_own_projects_store_beside_the_public_repo_stays_private(pub):
    """The engine's project mine has the public repo among its repos, but its store is the private brain's: not
    published, its decisions refused (the leak a published store must not open)."""
    idx = privateids.index(pub.parent / "ada-brain", "acme/engine")
    assert idx.own == ["mine"] and idx.published == []
    assert "adr-2026-03-04-sovereign-choice" in idx.ids


def test_an_id_another_store_holds_too_is_refused(ledger, pub):
    lab = pub.parent / "lab" / "notes" / "graph" / "nodes" / "work.yaml"
    lab.write_text(lab.read_text(encoding="utf-8") + "- {id: adr-2026-03-06-ledger-keeps-its-brain-public, type: ADR, "
                   'status: active, title: "A copy"}\n', encoding="utf-8")
    idx = privateids.index(pub.parent / "ada-brain", "acme/ledger")
    assert privateids.find("adr-2026-03-06-ledger-keeps-its-brain-public", idx) == [
        "the private ADR adr-2026-03-06-ledger-keeps-its-brain-public (lab:notes/graph)"]


def test_the_check_and_the_commit_guard_take_a_new_adr_in_a_public_brain(ledger, make_repo, capsys):
    """Both doors agree (the commit guard, then the check with its history): the public brain's ADR and its title
    pass, a private ADR's id is refused by each."""
    p = {"tool_name": "Bash", "tool_input": {"command": 'git add -A && git commit -m "ADR"'}, "cwd": str(ledger)}
    for text, refused in (("## 2026-03-06 The ledger keeps its brain in its public repo\n\n"
                           "adr-2026-03-06-ledger-keeps-its-brain-public\n", False),
                          ("Per adr-2026-03-04-sovereign-choice.\n", True)):
        (ledger / "notes" / "decisions.md").write_text(text, encoding="utf-8")
        reasons = [r for g, _, r, _ in guards.refusals(p) if g == "public"]
        assert bool(reasons) is refused and all("the private ADR adr-2026-03-04-sovereign-choice" in r
                                                for r in reasons)
        make_repo.commit(ledger, msg="ADR")
        assert cli.main(["check", "--public", "--repo", str(ledger), "--history"]) == int(refused)
        out = capsys.readouterr().out
        assert ("graph 0" in out) is not refused


def _rendered_files():
    """The engine's files a brain gets as they are or rendered: the Claude hooks, the templates (rules, CLAUDE.md,
    README, boundary.yaml, the schemas...)."""
    from pathlib import Path

    import brain
    root = Path(brain.__file__).parent
    for sub in ("adapters/claude/hooks", "templates"):
        yield from (f for f in sorted((root / sub).rglob("*")) if f.is_file() and f.suffix != ".pyc")


def test_the_engines_renderings_carry_no_item_id():
    """What a brain gets from the engine names no item, decision, feature, spec or lesson of the engine's own backlog
    (wi-brain-public-check-own-ids): a public brain's check would refuse each as another project's private id. The
    engine's ids are its project's (``wi-brain-...``) or dated decisions (``adr-2026-...``); a placeholder such as
    ``<adr-id>`` or ``wi-first`` names nothing and passes."""
    engine = re.compile(r"^[a-z]+-(?:brain-|\d{4}-\d{2}-\d{2}-)")
    found = [f"{f.name}:{n}: {m.group(1)}" for f in _rendered_files()
             for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1)
             for m in privateids.TOKEN.finditer(line) if engine.match(m.group(1))]
    assert found == []
    assert engine.match("wi-brain-x") and engine.match("adr-2026-01-02-x") and not engine.match("wi-first")


def test_the_scope_views_header_carries_no_item_id():
    from brain import scopes
    text = scopes.view_text(scopes.Tree())
    assert "Generated by `brain sync`" in text and not privateids.TOKEN.search(text)


# --- the index of a cold guard, kept between processes behind the class gate (wi-brain-guard-push-deadline-under-load)

@pytest.fixture
def cold(pub, monkeypatch):
    """``cold(brain)``: the index as a new process builds it (nothing kept in memory), every node file long written;
    ``cold.parsed``: the node files it parsed, ``cold.cache``: the cache folder's files as one text."""
    import os

    from brain import paths, yamlcache
    snapshots = pytest.importorskip("research_graph.snapshots")
    from research_graph import yamlio
    monkeypatch.delenv(yamlio.CACHE_ENV, raising=False)
    for name in ("ada-brain", "lab"):
        (pub.parent / name / ".git").mkdir()   # each store in a checkout, as a project's is
    real = yamlio.loads

    def fresh(brain, slug="acme/engine", old=True):
        for f in [p for r in (brain, brain.parent / "lab") for p in (r / "notes" / "graph" / "nodes").glob("*.yaml")]:
            if old:
                os.utime(f, ns=(1_700_000_000 * 10**9 + f.stat().st_size, 1_700_000_000 * 10**9 + f.stat().st_size))
        privateids._CACHE.clear()
        yamlio.clear()
        yamlcache._REPOS.clear()
        yamlcache._DIRS.clear()
        fresh.parsed = []
        with monkeypatch.context() as m:
            m.setattr(yamlio, "loads", lambda text: fresh.parsed.append(text) or real(text))
            idx = privateids.index(brain, slug)
        fresh.parsed = [t for t in fresh.parsed if t.startswith("- {id: ")]
        assert not snapshots.active()   # closed again: what the guard reads next is not kept
        return idx

    def kept():
        found = [f for f in (paths.brain_home() / "cache").rglob("*") if f.is_file()]
        return b"\n".join(f.read_bytes() for f in found).decode("latin-1")
    fresh.cache = kept
    return fresh


def _classed(brain, stores):
    data = json.loads((brain / config.FILE).read_text(encoding="utf-8"))
    data["classes"] = {"stores": stores}
    (brain / config.FILE).write_text(json.dumps(data), encoding="utf-8")


def test_a_second_process_takes_the_index_without_a_parse(pub, cold):
    brain = pub.parent / "ada-brain"
    first = cold(brain)
    assert len(cold.parsed) == 2 and first.ids and first.titles
    assert cold(brain) == first and cold.parsed == []
    # another public repo: the same stores, its own rules on them
    assert "wi-mine-task" in cold(brain, "acme/other").ids and cold.parsed == []


def test_a_store_that_changed_is_read_again_alone(pub, cold):
    brain = pub.parent / "ada-brain"
    cold(brain)
    f = brain / "notes" / "graph" / "nodes" / "work.yaml"
    new = '- {id: adr-2026-03-09-new, type: ADR, status: active, title: "A decision taken this very morning"}\n'
    f.write_text(f.read_text(encoding="utf-8") + new, encoding="utf-8")
    idx = cold(brain)
    assert "adr-2026-03-09-new" in idx.ids and len(cold.parsed) == 1   # the lab's store is not parsed again
    assert privateids.find("a decision taken this very morning", idx)
    f.unlink()
    assert "adr-2026-03-09-new" not in cold(brain).ids


def test_a_store_in_no_checkout_is_never_kept(pub, cold):
    """The class gate finds a project's floor by its checkout: a sealed project in a plain folder would pass it."""
    brain = pub.parent / "ada-brain"
    (brain / ".git").rmdir()
    want = cold(brain)
    assert "adr-2026-03-04-sovereign-choice" in want.ids and "sovereign" not in cold.cache()
    assert cold(brain) == want and len(cold.parsed) == 1   # the lab's store alone is kept


def test_a_file_changed_through_another_name_is_read_again(pub, cold):
    """A hard link: on Windows the folder's listing keeps the size and the time it had."""
    import os
    brain = pub.parent / "ada-brain"
    other = pub.parent / "other-name.yaml"
    os.link(brain / "notes" / "graph" / "nodes" / "work.yaml", other)
    cold(brain)
    with open(other, "a", encoding="utf-8") as fh:
        fh.write("- {id: adr-2026-03-09-linked, type: ADR, status: active, title: Linked}\n")
    assert "adr-2026-03-09-linked" in cold(brain, old=False).ids


def test_a_file_just_written_is_not_kept(pub, cold):
    """Its next write could leave its size and time as they are: read again by every process until it is 2 s old."""
    import os
    import time
    brain = pub.parent / "ada-brain"
    for r in (brain, brain.parent / "lab"):
        os.utime(r / "notes" / "graph" / "nodes" / "work.yaml", (time.time() + 60, time.time() + 60))
    cold(brain, old=False)
    cold(brain, old=False)
    assert len(cold.parsed) == 2


@pytest.mark.parametrize("damage", [lambda b: b[:len(b) // 2], lambda b: b"", lambda b: b"cos\nsystem\n(S'x'\ntR."])
def test_a_damaged_entry_is_read_again_never_taken_for_a_shorter_index(pub, cold, damage):
    from brain import paths
    brain = pub.parent / "ada-brain"
    first = cold(brain)
    found = list((paths.brain_home() / "cache" / "index").glob("private-ids-*.pkl"))
    assert len(found) == 2
    for f in found:
        f.write_bytes(damage(f.read_bytes()))
    assert cold(brain) == first and len(cold.parsed) == 2


def test_a_private_title_is_kept_only_where_the_class_gate_allows(pub, cold):
    """The titles are private: a private or confidential store's go to the index's own folder (sealed), never to the
    YAML cache beside it; a sealed store's never touch the disk, and what an earlier class left is removed."""
    from brain import paths
    brain = pub.parent / "ada-brain"
    ids, title = "adr-2026-03-04-sovereign-choice", "choix souverains"
    want = cold(brain)
    assert ids in cold.cache() and not (paths.brain_home() / "cache" / "yaml").exists()
    _classed(brain, {"records": {"class": "confidential", "paths": ["notes/**"]}})
    assert cold(brain) == want and ids in cold.cache()
    _classed(brain, {"records": {"class": "sealed", "paths": ["notes/**"]}})
    assert cold(brain) == want
    assert ids not in cold.cache() and title not in cold.cache()
    assert cold(brain) == want and len(cold.parsed) >= 1   # read from its files each time


@pytest.mark.parametrize("stores", [
    {"records": {"class": "confidential", "paths": ["notes/**"]},
     "cache": {"class": "private", "paths": ["$BRAIN_HOME/cache/index"]}},   # a folder looser than sealed
    {"records": {"class": "no-such-class", "paths": ["notes/**"]}},          # classes that cannot be read
])
def test_the_gate_fails_closed(pub, cold, stores):
    brain = pub.parent / "ada-brain"
    want = cold(brain).ids
    import shutil

    from brain import paths
    shutil.rmtree(paths.brain_home() / "cache")
    _classed(brain, stores)
    assert cold(brain).ids == want
    assert "sovereign" not in cold.cache()


def test_without_a_gate_or_a_cache_the_answer_is_the_same(pub, cold, monkeypatch):
    from brain import yamlcache
    from research_graph import yamlio
    brain = pub.parent / "ada-brain"
    with monkeypatch.context() as m:
        m.setattr(yamlcache, "gates", lambda *a: (_ for _ in ()).throw(RuntimeError("no gate")))
        want = cold(brain)
        assert want.ids and cold(brain) == want and len(cold.parsed) == 2
    from research_graph import snapshots
    with monkeypatch.context() as m:
        m.setattr(snapshots, "cached", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("a cache that fails")))
        assert cold(brain) == want and not want.errors
    monkeypatch.setenv(yamlio.CACHE_ENV, "0")
    assert cold(brain) == want and len(cold.parsed) == 2 and cold.cache() == ""


def test_a_store_that_does_not_load_is_said_by_every_process(pub, cold):
    brain = pub.parent / "ada-brain"
    (pub.parent / "lab" / "notes" / "graph" / "nodes" / "work.yaml").write_text("- {id: [\n", encoding="utf-8")
    for _ in range(2):
        idx = cold(brain)
        assert len(idx.errors) == 1 and "lab:notes/graph are not checked" in idx.errors[0]
        assert "adr-2026-03-04-sovereign-choice" in idx.ids
