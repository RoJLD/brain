"""The personal graph's ids and ADR titles a public repo refuses (wi-brain-public-private-ids, brain.privateids): the
``graph`` check of brain check --public and of the public commit guard."""

import json
import os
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
         "public": {"repos": ["acme/engine"], "derive": [], "message_guard": True,   # the graph check alone (brain.denylist apart)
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


def test_a_commit_message_may_not_name_a_private_decision_and_a_pull_request_text_may(pub):
    """A pull request's Contract: line has to name the private ADR (brain.contracts), as brain merge-ready lets it."""
    line = "Contract: owner-card v1 adr-2026-03-04-sovereign-choice"

    def said(command):
        p = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(pub)}
        return [reason for g, check, reason, _ in guards.refusals(p) if (g, check) == ("public", "message")]
    (reason,) = said(f'git commit --allow-empty -m "The cap" -m "{line}"')
    assert "the private ADR adr-2026-03-04-sovereign-choice" in reason
    assert said(f'gh pr create -t "The cap" -b "{line}"') == []


# --- the guard hook's reading (wi-brain-guard-faster) -----------------------------------------------------------------

def _old(brain):
    """Every nodes file written long enough ago for the cache to keep it."""
    for f in brain.parent.rglob("*.yaml"):
        os.utime(f, ns=(1_700_000_000_000_000_000,) * 2)


def _same(line, brain, slug="acme/engine"):
    quick = privateids.quick(brain, slug)
    assert isinstance(quick, privateids.Quick)
    full = privateids.find(line, privateids.index(brain, slug))
    assert privateids.find(line, quick) == full, line
    return full


def test_the_quick_index_finds_what_the_whole_one_finds(pub, brain_home):
    brain = pub.parent / "ada-brain"
    _old(brain)
    idx = privateids.index(brain, "acme/engine")
    titles = [" ".join(k) for keys in idx.titles.values() for k in keys]
    assert idx.ids and titles
    for _ in range(2):   # built, then read from the cache
        for nid in idx.ids:
            assert _same(f"see {nid}", brain) and _same(f"{nid}.md, {nid}.", brain)
            _same(f"x{nid} {nid}-more", brain)
        for t in titles:
            assert _same(f"As decided: {t.upper()} and more", brain)
            _same(" ".join(t.split()[:-1]), brain)
        assert _same("nothing private, wi-invented-here, adr-2026-01-01-x", brain) == []
    kept = (brain_home / "cache" / "private-ids.json").read_text(encoding="utf-8")
    assert not [x for x in (*idx.ids, *titles) if x in kept]   # hashes, never an id nor a title


def test_the_quick_index_reads_a_change_and_each_repo_its_own(pub, brain_home):
    brain = pub.parent / "ada-brain"
    _old(brain)
    assert _same("see wi-brand-new", brain) == []
    store = next(p for p in brain.rglob("nodes") if p.is_dir())
    f = store / "zz-new.yaml"
    f.write_text("- {id: wi-brand-new, type: WorkItem, status: todo, title: \"New\"}\n", encoding="utf-8")
    kept = json.loads((brain_home / "cache" / "private-ids.json").read_text(encoding="utf-8"))["files"]
    quick = privateids.quick(brain, "acme/elsewhere")
    assert quick.may_hold("see wi-brand-new")   # just written: read, not kept
    assert str(f) not in json.loads((brain_home / "cache" / "private-ids.json").read_text(encoding="utf-8"))["files"]
    _old(brain)
    assert privateids.quick(brain, "acme/elsewhere").may_hold("see wi-brand-new")
    now = json.loads((brain_home / "cache" / "private-ids.json").read_text(encoding="utf-8"))["files"]
    assert set(now) - set(kept) == {str(f)}
    f.unlink()
    assert not privateids.quick(brain, "acme/elsewhere").may_hold("see wi-brand-new")
    for slug in ("acme/engine", "acme/other"):   # an own project's id passes in its repo alone
        _same("see wi-mine-task", brain, slug)


@pytest.mark.parametrize("text", ["", "{", "[]", '{"v": 1, "files": []}', '{"v": 1, "files": {"x": 3}}', '{"v": 0}'])
def test_a_cache_that_does_not_read_is_built_again(pub, brain_home, text):
    brain = pub.parent / "ada-brain"
    _old(brain)
    (brain_home / "cache").mkdir(parents=True, exist_ok=True)
    (brain_home / "cache" / "private-ids.json").write_text(text, encoding="utf-8")
    for nid in privateids.index(brain, "acme/engine").ids:
        assert _same(f"see {nid}", brain)


def test_a_nodes_file_that_does_not_parse_gives_the_whole_index_and_its_errors(pub, brain_home):
    brain = pub.parent / "ada-brain"
    store = next(p for p in brain.rglob("nodes") if p.is_dir())
    (store / "broken.yaml").write_text("- {id: [\n", encoding="utf-8")
    idx = privateids.quick(brain, "acme/engine")
    assert isinstance(idx, privateids.Index) and idx.errors
