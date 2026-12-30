"""What the public check reads of the private side beyond its lists of words: the ADRs of a pull request's text, the
nodes of the scope tree, the exception not merged yet, the lines published already, the last release's text; and the
warning on a project's name that is a common word. Every name is invented."""

import json
import re
from pathlib import Path

import pytest
from brain import cli, config, guards, mergeready, privatetext, privatetree, public, publishednames
from conftest import run_git

TITLE = "Les choix souverains du moteur public"
ADR = "adr-2026-03-04-les-choix-souverains-du-moteur-public"
DRAFT = "adr-2026-12-11-the-orchard-keeps-its-own-ladder"
SCOPES = """\
v: 1
scopes:
  apps: {type: folder, title: Applications of Ada}
  garden: {type: folder, title: Garden, parent: apps, classes: {floor: private}}
"""
RULE = "never lend the tall green ladder of ours before the last apple is picked by hand"


@pytest.fixture
def ada(tmp_path, monkeypatch, make_repo):
    """(Ada's brain, a git checkout with a remote; the public engine's checkout, its main on its remote)."""
    brain = make_repo("ada-brain", {
        "notes/graph/schema.yaml": "owner: Ada\nnode_types: [WorkItem, ADR]\n",
        "notes/graph/nodes/work.yaml": f'- {{id: {ADR}, type: ADR, status: active, title: "{TITLE}"}}\n',
        "notes/decisions.md": f"# Decisions\n\n## 2026-03-04 — {TITLE}\n\nWhy.\n",
        "notes/decisions/.keep": "", "rules/global.md": f"# Rules\n\n{RULE}\n",
        "projects.yaml": "mine: {root: ., repos: [., ../engine]}\norchard: {title: The orchard, parent: garden, "
                         "access: read}\n",
        "scopes.yaml": SCOPES,
        config.FILE: json.dumps({"v": 1, "identity": {"owner": "Ada"}, "rules": ["rules/global.md"],
                                 "public": {"repos": ["acme/engine"], "deny": {"people": ["Zebulon"]}}}),
    })
    for k, v in (("BRAIN_CONFIG", config.FILE), ("BRAIN_PROJECTS", "projects.yaml")):
        monkeypatch.setenv(k, str(brain / v))
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setattr(guards, "gitleaks", lambda repo: None)
    engine = make_repo("engine", {"README.md": "# engine\n\nA graph engine.\n", "notes/journal.md": "# Journal\n"})
    run_git(engine, "remote", "add", "origin", "https://github.com/acme/engine.git")
    run_git(engine, "update-ref", "refs/remotes/origin/main", "HEAD")
    return brain, engine


def _write(repo, rel, text):
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    (repo / rel).write_text(text, encoding="utf-8")
    run_git(repo, "add", "-A")


def _whats(data, check):
    return [(f["path"], f["line"], f["what"]) for f in data["findings"] if f["check"] == check]


# --- a pull request's text


def _pr(engine, text):
    return _whats(public.check(engine, history=True, pr_body=text), "graph")


def test_a_pr_text_with_a_private_adr_title_is_refused_and_a_contract_line_names_its_id(ada):
    _, engine = ada
    run_git(engine, "commit", "-q", "--allow-empty", "-m", "work")
    assert _pr(engine, f"A change.\n\nContract: queue v2 {ADR}\n") == []
    assert _pr(engine, f"- **Contract: queue v2 {ADR}\n") == []
    (one,) = _pr(engine, f"It follows « {TITLE} ».\n")
    assert ADR in one[2]
    assert _pr(engine, f"It follows {ADR}.\n") and _pr(engine, f"Contract: queue v2 ({TITLE})\n")


def test_an_adr_of_an_open_worktree_or_merged_and_not_pulled_is_refused_in_a_pr_text(ada, tmp_path):
    brain, engine = ada
    run_git(engine, "commit", "-q", "--allow-empty", "-m", "work")
    body = "Now the orchard keeps its own ladder.\n"
    assert _pr(engine, body) == []
    records = tmp_path / "records"
    run_git(brain, "worktree", "add", "-q", "-b", "records", str(records))
    _write(records, f"notes/decisions/{DRAFT}.md",
           "---\nformat: 1\nkind: adr\nat: 2026-12-11T09:00:00Z\n---\n\n## 2026-12-11 — The orchard keeps its own "
           "ladder\n\nWhy.\n")
    assert DRAFT in _pr(engine, body)[0][2]
    run_git(records, "commit", "-q", "-m", "the decision")
    run_git(brain, "update-ref", "refs/remotes/origin/main", "records")   # merged, fetched, not pulled
    run_git(brain, "worktree", "remove", "--force", str(records))
    run_git(brain, "branch", "-q", "-D", "records")
    (one,) = _pr(engine, body)
    assert DRAFT in one[2] and "not pulled here" in one[2]


def test_merge_ready_reads_a_public_prs_text_the_same_way(ada, monkeypatch):
    _, engine = ada
    monkeypatch.setattr(mergeready, "_public_head", lambda *a: (True, "stamped"))
    monkeypatch.setattr(public, "copied", lambda *a, **k: ([], ""))

    def blocks(title, body, slug="acme/engine"):
        g = mergeready.Gate(7, slug)
        mergeready._public(g, {"title": title, "body": body}, config.load(), engine, "origin")
        return [c["detail"] for c in g.blocks]
    assert blocks("A change", f"Contract: queue v2 {ADR}") == []
    assert ADR in blocks(TITLE, "")[0] and blocks("A change", f"see {ADR}")
    assert blocks(TITLE, "", "acme/other") == []   # a private repo's PR


# --- a node of the scope tree


@pytest.mark.parametrize("text, hit", [
    ("garden: {type: folder, parent: apps}", "garden"),
    ("{'parent': 'apps', 'id': 'garden'}", "garden"),
    ('{"floor": "private", "id": "Garden"}', "garden"),
    ("  apps:\n    type: folder\n    title: applications  of Ada\n", "apps"),
    ("orchard: {title: The orchard}", "orchard"),
    ("apps: {type: folder, title: Apps}", ""), ("garden: {parent: work}", ""), ("the garden is under apps", ""),
    ("garden:\nparent: apps\n", ""), ("the title of garden: apps", ""),
    ("garden: {parent: apps}   # public-check:allow", ""),
])
def test_a_node_of_the_private_tree_is_refused_whatever_its_shape(ada, text, hit):
    _, engine = ada
    _write(engine, "tests/tree.yaml", f"# a fixture\n{text}\n")
    found = _whats(public.check(engine), "graph")
    assert [f[0] for f in found] == (["tests/tree.yaml"] if hit else []), found
    assert all(hit in f[2].casefold() and "scope tree" in f[2] for f in found), found


def test_the_engines_own_spheres_the_public_names_and_global_are_no_node(tmp_path):
    from brain import scopes
    sphere, title = next(iter(scopes.DEFAULT_SPHERES.items()))
    (tmp_path / "scopes.yaml").write_text(
        f"v: 1\nscopes:\n  {sphere}: {{type: sphere, title: {json.dumps(title)}}}\n"
        "  tools: {type: folder, title: Tools, parent: work}\n", encoding="utf-8")
    cfg = config.Config(None, tmp_path, {"public": {"public_names": {"tools": "a public repo"}}})
    assert privatetree.nodes(cfg) == {}


# --- a line published already, an exception not merged yet


def test_a_published_line_of_an_append_only_file_passes_and_a_new_one_does_not(ada, make_repo):
    _, engine = ada
    make_repo.commit(engine, {"notes/journal.md": "# Journal\n\nZebulon asked.\n", "README.md": "By Zebulon.\n"})
    assert len(_whats(public.check(engine), "denied")) == 2   # not on the remote yet
    run_git(engine, "update-ref", "refs/remotes/origin/main", "HEAD")
    _write(engine, "notes/journal.md", "# Journal\n\nA new entry above.\n\nZebulon asked.\n")
    data = public.check(engine)
    assert _whats(data, "denied") == [("README.md", 1, _whats(data, "denied")[0][2])]   # no append-only file
    assert any("1 line(s) of append-only files" in n for n in data["notes"]), data["notes"]
    _write(engine, "notes/journal.md", "# Journal\n\nZebulon asked.\nZebulon asked again.\n")
    assert ("notes/journal.md", 4) in [f[:2] for f in _whats(public.check(engine), "denied")]


def test_an_exception_written_in_another_worktree_or_not_pulled_is_said(ada, tmp_path):
    brain, engine = ada
    _write(engine, "docs/about.md", "By Zebulon.\n")

    def notes():
        return [n for n in public.check(engine)["notes"] if "public.allow of" in n]
    assert notes() == []
    other = tmp_path / "allow"
    run_git(brain, "worktree", "add", "-q", "-b", "allow", str(other))
    data = json.loads((other / config.FILE).read_text(encoding="utf-8"))
    data["public"]["allow"] = {"docs/about.md": "its author", "docs/else.md": "another"}
    _write(other, config.FILE, json.dumps(data))
    (one,) = notes()
    assert "excepts docs/about.md, not merged" in one and "BRAIN_CONFIG=" in one
    run_git(other, "commit", "-q", "-m", "allow")
    run_git(brain, "update-ref", "refs/remotes/origin/main", "allow")
    (one,) = notes()
    assert "merged and not pulled: git pull" in one
    assert public.check(engine)["counts"]["denied"] == 1   # said, never taken


# --- the private text the last release holds


def test_a_note_that_quotes_the_last_release_is_no_private_text(ada, make_repo, capsys):
    _, engine = ada
    args = ["check", "--public", "--private-text", "--repo", str(engine)]
    make_repo.commit(engine, {"docs/help.md": f"It says: {RULE}.\n"})
    assert cli.main(args) == 1 and "text 1" in capsys.readouterr().out   # no release holds it
    run_git(engine, "tag", "v1")
    assert cli.main(args) == 1   # the release being checked is never its own past
    make_repo.commit(engine, {"src/x.py": f'"""{RULE}"""\n'})
    assert cli.main(args) == 1   # a tag that no remote's branch holds published nothing
    run_git(engine, "update-ref", "refs/remotes/origin/main", "HEAD")
    capsys.readouterr()
    code, out = cli.main(args), capsys.readouterr().out
    assert code == 0, out
    assert re.search(r"2 passage\(s\) .* in v1 already.*docs/help\.md:1 \(rules/global\.md\)", out), out


def test_a_passage_longer_than_the_released_one_is_refused():
    words = RULE.split()
    idx = {tuple(words[i:i + 8]): "rules.md" for i in range(len(words) - 7)}
    (_, _, windows), = privatetext.runs(RULE, idx)
    old = privatetext.released([" ".join(words[:10])], set(windows))
    assert len(old) == 3 and not old.issuperset(windows)
    assert privatetext.scan(RULE, idx) == [(1, "rules.md")]


# --- a project's name that is a common word


def test_a_name_that_is_an_engine_word_or_published_already_is_warned_about(ada, make_repo, capsys):
    brain, engine = ada
    cfg = config.load()
    assert "research" in publishednames.engine_words()
    (word,) = publishednames.warnings(cfg, ["research"])
    assert "one of the engine's own words" in word
    make_repo.commit(engine, {"docs/a.md": "The ladder.\nA Ladder, tall.\nladders\n", "docs/b.md": "ladder ladder\n"})
    run_git(engine, "update-ref", "refs/remotes/origin/main", "HEAD")
    (line,) = publishednames.warnings(cfg, ["ladder", "zinnia"])
    assert "acme/engine publishes it already, on 3 line(s) (docs/a.md:1, docs/a.md:2, docs/b.md:1)" in line
    assert cli.main(["--root", str(brain), "project", "add", "ladder", "--read", "--title", "one more"]) == 0
    assert "warning: public: the project name 'ladder'" in capsys.readouterr().out
    off = config.Config(cfg.file, cfg.root, {**cfg.data, "public": {**cfg.data["public"], "derive": []}})
    assert publishednames.warnings(off, ["ladder"]) == []


def test_check_all_warns_about_the_registrys_names(ada, make_repo, capsys):
    brain, engine = ada
    make_repo.commit(engine, {"docs/a.md": "An orchard.\n"})
    run_git(engine, "update-ref", "refs/remotes/origin/main", "HEAD")
    cli.main(["--root", str(brain), "check", "--all"])
    assert "warning: public: the project name 'orchard'" in capsys.readouterr().out


# --- a merge's own binary file


def test_a_merges_own_lines_of_a_file_git_calls_binary_are_read_as_text(ada, make_repo):
    """``-diff`` hides a file's lines, and in a merge's combined patch --text shows none of them."""
    _, engine = ada
    base = run_git(engine, "rev-parse", "HEAD").strip()
    make_repo.commit(engine, {".gitattributes": "*.dat -diff\n", "x.dat": "one\n"})
    run_git(engine, "switch", "-q", "-c", "side", base)
    make_repo.commit(engine, {"x.dat": "two\n"})
    run_git(engine, "switch", "-q", "main")
    run_git(engine, "merge", "-q", "--no-commit", "-X", "ours", "side")
    _write(engine, "x.dat", "one\ntwo\nby Zebulon\n")
    run_git(engine, "commit", "-q", "-m", "merged")
    merge = run_git(engine, "rev-parse", "HEAD").strip()
    _write(engine, "x.dat", "one\n")
    run_git(engine, "commit", "-q", "-m", "out")
    r = public.rules(config.load(), "acme/engine")
    found, _ = public.scan_history(engine, ["HEAD", "--not", base], r, text=True)
    assert [(f.path, f.line, f.commit) for f in found if f.check == "denied"] == [("x.dat", 3, merge)]
    rows = [p.rows for p in public.passages(engine, ["HEAD", "--not", base], text=True) if p.path == "x.dat"]
    assert any((3, "by Zebulon") in r for r in rows), rows


def test_a_git_that_cannot_say_whether_the_clone_is_shallow_counts_as_shallow(tmp_path: Path):
    assert public.shallow(tmp_path) is True   # no repository: git answers nothing
