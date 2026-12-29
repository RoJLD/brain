"""The public check on the two leaks it let through (wi-brain-public-check-host-and-private-text), with invented data: a
machine named in a registry but not yet in config.json hosts (brain.denylist), and a private repo's commit subjects
copied as test fixtures, a sentence of its documents in a message or a PR body (brain.privatecopy). Owner Ada: her
brain, her private orchard, her public engine acme/engine."""

import io
import json
import subprocess

import pytest
from conftest import run_git

from brain import cli, config, denylist, features, mergeready, privatecopy, public, readme

SUBJECT = "Pruning ladder: the tall row is ORD-031, not ORD-029 (the cider lot holds 029)"
SENTENCE = ("The north gate stays shut from October to March, since the deer found the young pear trees "
            "behind the old press.")
SHORT = "Water the pears"
GH_PRS = public.gh_prs   # the real reader: conftest.py replaces it in every test


@pytest.fixture
def ada(tmp_path, monkeypatch, make_repo):
    """Ada's brain and registry, her private orchard, and the public engine's checkout, its main published."""
    brain = tmp_path / "ada-brain"
    brain.mkdir()
    orchard = make_repo("orchard", {"README.md": f"# Orchard\n\n{SENTENCE}\n\n```bash\nmake press && make bottle "
                                                 "&& make label && make crate && make ship && make rest\n```\n",
                                    "notes.py": "def press(apples, pears, quinces, plums, medlars, sloes, figs, "
                                                "grapes, cherries): ...\n"})
    run_git(orchard, "commit", "-q", "--allow-empty", "-m", SUBJECT)
    run_git(orchard, "commit", "-q", "--allow-empty", "-m", SHORT)
    run_git(orchard, "commit", "-q", "--allow-empty", "-m",
            "Merge pull request #12 from ada/claude/the-cider-press-of-the-north-gate")
    engine = make_repo("engine", {"README.md": "# engine\n\nA graph engine.\n"})
    run_git(engine, "remote", "add", "origin", "https://github.com/acme/engine.git")
    run_git(engine, "update-ref", "refs/remotes/origin/main", "HEAD")
    run_git(engine, "switch", "-q", "-c", "feat/pour")
    (brain / "projects.yaml").write_text("ada-brain:\n  root: .\n  repos: [., ../engine]\norchard: {root: ../orchard}\n"
                                         "attic: {root: ../attic}\n", encoding="utf-8")

    def write(**data):
        (brain / config.FILE).write_text(json.dumps({
            "v": 1, "identity": {"owner": "Ada"},
            **{"public": {"repos": ["acme/engine"], "deny": {"people": ["Ada"]}, **data.pop("public", {})}, **data}}),
            encoding="utf-8")
    write()
    monkeypatch.setenv("BRAIN_CONFIG", str(brain / config.FILE))
    monkeypatch.setenv("BRAIN_PROJECTS", str(brain / "projects.yaml"))
    return type("Ada", (), {"brain": brain, "orchard": orchard, "engine": engine, "write": staticmethod(write)})


def findings(ada, **kw) -> list[tuple[str, str, int]]:
    data = public.check(ada.engine, config.load(), history=True, **kw)
    return [(f["check"], f["path"], f["line"]) for f in data["findings"]]


def test_a_private_repo_s_commit_subjects_copied_as_fixtures_are_refused(ada, make_repo, capsys):
    make_repo.commit(ada.engine, {"tests/test_renumber.py": f"CASES = [\n    (\"{SUBJECT}\", True),\n]\n"})
    assert cli.main(["check", "--public", "--repo", str(ada.engine), "--history"]) == 1
    out = capsys.readouterr().out
    assert "tests/test_renumber.py:2: copied: 8 words or more of a commit subject of orchard" in out
    assert "nothing is stamped" in out and "cider" not in out and "ladder" not in out   # the place, never the text
    assert "private repos compared: 1 (1 of the registry not on this machine: not compared)" in out


def test_a_name_changed_in_the_middle_hides_nothing_around_it(ada, make_repo):
    make_repo.commit(ada.engine, {"tests/t.py": f"X = '{SUBJECT.replace('cider', 'parser')}'\n"})
    assert findings(ada) == [("copied", "tests/t.py", 1)]


def test_a_document_s_sentence_is_refused_in_a_file_a_message_and_a_pr(ada, make_repo, monkeypatch, tmp_path, capsys):
    make_repo.commit(ada.engine, {"docs/a.md": "# A\n\nIntro.\n" + SENTENCE.replace(" since", "\nsince").upper() + "\n"},
                     msg=f"Pour slower\n\n{SENTENCE}")
    commits = [("copied", "<message>", 3), ("copied", "docs/a.md", 4)]
    assert sorted(findings(ada)) == commits
    body = tmp_path / "body.md"
    body.write_text(f"Fixes the pour.\n\n{SENTENCE}\n", encoding="utf-8")
    run_git(ada.engine, "update-ref", "refs/remotes/origin/feat/pour", "HEAD")   # the commits pushed: still read
    assert sorted(findings(ada, pr_body=body.read_text(encoding="utf-8"))) == [("copied", "<PR body>", 3), *commits]
    assert cli.main(["check", "--public", "--repo", str(ada.engine), "--history", "--pr-body", str(body)]) == 1
    assert "<PR body>:3: copied: 12 words or more of a document of orchard" in capsys.readouterr().out
    monkeypatch.setattr(public, "gh_prs", lambda repo, slug, branch: [
        {"number": 7, "title": "Pour slower", "body": f"Why.\n{SENTENCE}\nby Ada"}] if branch == "feat/pour" else [])
    assert sorted(findings(ada)) == [("copied", "<PR 7>", 2), *commits, ("denied", "<PR 7>", 3)]


def test_a_pr_s_contract_line_may_name_its_decision(ada, make_repo):
    """CONTRIBUTING asks the PR's body for « Contract: <id> v<N> adr-<id> »: an ADR's id there is no leak, as in
    brain merge-ready; in the commits it still is (brain.privateids)."""
    store = ada.brain / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "schema.yaml").write_text("node_types: [ADR]\nedge_types: [supersedes]\nstatuses: [active]\n",
                                       encoding="utf-8")
    (store / "nodes" / "d.yaml").write_text(
        "- {id: adr-2026-01-02-pour-slower, type: ADR, status: active, title: Pour slower}\n", encoding="utf-8")
    line = "Contract: cli adr-2026-01-02-pour-slower"
    assert findings(ada, pr_body=line) == []
    make_repo.commit(ada.engine, {"docs/x.md": f"{line}\n"})
    assert findings(ada) == [("graph", "docs/x.md", 1)]


def test_what_is_no_copy_passes_and_is_stamped(ada, make_repo, capsys):
    words = SENTENCE.split()
    make_repo.commit(ada.engine, {
        "docs/a.md": f"{' '.join(words[:11])}.\n\nOther words.\n\n{' '.join(words[11:])}\n",   # 11 words: no window
        "docs/b.md": f"{SHORT}\n",                                                              # a short subject
        "Makefile": "all:\n\tmake press && make bottle && make label && make crate && make ship && make rest\n",
        "src/p.py": "def press(apples, pears, quinces, plums, medlars, sloes, figs, grapes, cherries): ...\n"},
        msg="Merge pull request #12 from ada/claude/the-cider-press-of-the-north-gate".replace("ada", "bea"))
    assert cli.main(["check", "--public", "--repo", str(ada.engine), "--history"]) == 0
    assert "green: stamped" in capsys.readouterr().out


def test_two_hunks_of_a_file_never_join_into_one_passage(ada, make_repo):
    words = SUBJECT.split()
    make_repo.commit(ada.engine, {"a.md": "\n".join(f"filler {i}" for i in range(9)) + "\n"})
    run_git(ada.engine, "update-ref", "refs/remotes/origin/main", "HEAD")
    lines = [f"filler {i}" for i in range(9)]
    lines[1], lines[6] = " ".join(words[:6]), " ".join(words[6:10])
    make_repo.commit(ada.engine, {"a.md": "\n".join(lines) + "\n"})
    assert findings(ada) == []


def test_what_the_public_repo_already_published_is_no_leak(ada, make_repo):
    make_repo.commit(ada.engine, {"docs/old.md": SENTENCE + "\n"})
    run_git(ada.engine, "update-ref", "refs/remotes/origin/main", "HEAD")
    make_repo.commit(ada.engine, {"docs/moved.md": SENTENCE + "\n", "docs/new.md": SUBJECT + "\n"})
    assert findings(ada) == [("copied", "docs/new.md", 1)]


@pytest.fixture
def template(ada, make_repo):
    """A public template acme/template, its main published with SENTENCE, that the registry names beside the orchard."""
    repo = make_repo("template", {"README.md": "# template\n", "docs/gate.md": f"# Gate\n\n{SENTENCE}\n"})
    run_git(repo, "remote", "add", "origin", "https://github.com/acme/template.git")
    run_git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    with (ada.brain / "projects.yaml").open("a", encoding="utf-8") as f:
        f.write("nursery: {root: ../template}\n")
    ada.listed = {"repos": ["acme/engine", "acme/template"], "published_from": ["acme/template"]}
    return repo


def test_a_first_push_may_repeat_what_a_public_template_published_and_nothing_else(ada, template, make_repo):
    run_git(ada.engine, "update-ref", "-d", "refs/remotes/origin/main")   # nothing of the engine is published yet
    make_repo.commit(ada.engine, {"docs/gate.md": SENTENCE + "\n", "docs/new.md": SUBJECT + "\n",
                                  "docs/by.md": "Written by Ada.\n"})
    ada.write(public={"repos": ["acme/engine", "acme/template"]})
    others = [("copied", "docs/new.md", 1), ("denied", "docs/by.md", 1)]
    assert sorted(findings(ada)) == [("copied", "docs/gate.md", 1), *others]
    ada.write(public=ada.listed)
    assert sorted(findings(ada)) == others


@pytest.mark.parametrize("why", ["not public", "not here", "never fetched", "not published yet"])
def test_a_template_that_published_nothing_here_excuses_nothing(ada, template, make_repo, capsys, why):
    if why == "not public":
        ada.listed["repos"] = ["acme/engine"]
    elif why == "not here":
        ada.listed["published_from"] = ["acme/elsewhere"]
        ada.listed["repos"].append("acme/elsewhere")
    elif why == "never fetched":
        run_git(template, "update-ref", "-d", "refs/remotes/origin/main")
    else:   # the sentence is in its checkout only
        run_git(template, "rm", "-q", "docs/gate.md")
        run_git(template, "commit", "-q", "-m", "Gate out")
        bare = run_git(template, "commit-tree", "HEAD^{tree}", "-m", "Start").strip()
        run_git(template, "update-ref", "refs/remotes/origin/main", bare)
        run_git(template, "reset", "-q", "--hard", "HEAD~1")
    ada.write(public=ada.listed)
    make_repo.commit(ada.engine, {"docs/gate.md": SENTENCE + "\n"})
    assert ("copied", "docs/gate.md", 1) in findings(ada)
    cli.main(["check", "--public", "--repo", str(ada.engine), "--history"])
    assert ("public.published_from not read" in capsys.readouterr().out) == (why != "not published yet")


def test_a_stamp_made_with_another_list_of_templates_is_refused(ada, template):
    ada.write(public={"repos": ["acme/engine", "acme/template"]})
    before = public.rules_hash(config.load())
    ada.write(public={"repos": ["acme/engine", "acme/template"], "published_from": []})
    assert public.rules_hash(config.load()) == before   # the stamps of a config without the key stay good
    ada.write(public=ada.listed)
    assert public.rules_hash(config.load()) != before


def test_the_owner_s_exceptions(ada, make_repo):
    make_repo.commit(ada.engine, {"docs/quoted.md": SENTENCE + "\n",
                                  "docs/line.md": f"{SENTENCE} <!-- {public.ALLOW_MARK} -->\n"})
    assert findings(ada) == [("copied", "docs/quoted.md", 1)]
    ada.write(public={"allow": {"docs/quoted.md": "a quotation the owner allowed"}})
    assert findings(ada) == []
    ada.write(public={"public_names": {"orchard": "a public repo"}})
    assert findings(ada) == []


def test_the_brain_s_own_planning_repo_is_not_compared(ada, make_repo):
    """The engine's planning repo (a repo of the project the public one belongs to) describes it in the same words."""
    run_git(ada.brain, "init", "-q")
    (ada.brain / "plan.md").write_text("# Plan\n\nThe pour waits for the scale to settle, then starts again from the "
                                       "last weight it read.\n", encoding="utf-8")
    run_git(ada.brain, "add", "plan.md")
    run_git(ada.brain, "commit", "-q", "-m", "plan")
    make_repo.commit(ada.engine, {"docs/p.md": "The pour waits for the scale to settle, then starts again from the last "
                                               "weight it read.\n"})
    assert findings(ada) == []


def _leak(ada, make_repo) -> None:
    make_repo.commit(ada.engine, {"docs/new.md": SUBJECT + "\n"})


def test_a_private_clone_with_the_public_repo_as_its_upstream_is_compared(ada, make_repo):
    run_git(ada.orchard, "remote", "add", "origin", "https://github.com/ada/orchard.git")
    run_git(ada.orchard, "remote", "add", "upstream", "https://github.com/acme/engine.git")
    _leak(ada, make_repo)
    assert findings(ada) == [("copied", "docs/new.md", 1)]
    run_git(ada.orchard, "remote", "set-url", "origin", "https://github.com/acme/engine.git")   # a public clone
    assert findings(ada) == []


@pytest.mark.parametrize("entry", ["{root: ../orchard, access: raed}", "{root: ../orchard, access: read}",
                                   "{root: ../orchard/beds}"])
def test_an_entry_the_registry_skips_or_a_subfolder_is_compared(ada, make_repo, entry):
    (ada.orchard / "beds").mkdir()
    f = ada.brain / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("{root: ../orchard}", entry), encoding="utf-8")
    _leak(ada, make_repo)
    assert findings(ada) == [("copied", "docs/new.md", 1)]


def test_a_private_repo_named_as_the_engine_is_compared(ada, make_repo, tmp_path):
    """Another project's repo that bears the public repo's name, its own checkout here: not the public repo's own."""
    (tmp_path / "other").mkdir()
    ada.orchard.rename(tmp_path / "other" / "engine")
    f = ada.brain / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("../orchard", "../other/engine"), encoding="utf-8")
    _leak(ada, make_repo)
    assert findings(ada) == [("copied", "docs/new.md", 1)]


def test_a_repo_not_public_yet_is_never_compared_with_itself(ada, make_repo, tmp_path):
    ada.write(public={"repos": ["acme/other"]})
    f = ada.brain / "projects.yaml"
    f.write_text("ada-brain: {root: .}\nengine: {root: ../engine}\n", encoding="utf-8")
    run_git(ada.engine, "remote", "remove", "origin")
    make_repo.commit(ada.engine, {"docs/new.md": SENTENCE + "\n"}, msg=SUBJECT)
    assert not any(f[0] == "copied" for f in findings(ada))
    assert ("denied", "<PR body>", 1) in findings(ada, pr_body="by Ada")   # a body given is read, public or not


def test_a_span_or_an_open_fence_hides_no_prose_and_a_large_document_is_read(ada, make_repo):
    (ada.orchard / "a.md").write_text(f"```ok``` inline\n\n{SENTENCE.replace('north', 'south')}\n", encoding="utf-8")
    (ada.orchard / "b.md").write_text(f"```\nopen\n\n{SENTENCE.replace('north', 'east')}\n", encoding="utf-8")
    (ada.orchard / "c.md").write_text("x\n" * 600_000 + SENTENCE.replace("north", "west") + "\n", encoding="utf-8")
    run_git(ada.orchard, "add", "-A")
    make_repo.commit(ada.engine, {f"docs/{w}.md": " ".join(SENTENCE.replace("north", w).split()[:12]) + "\n"
                                  for w in ("south", "east", "west")})
    assert sorted(findings(ada)) == [("copied", f"docs/{w}.md", 1) for w in ("east", "south", "west")]


def test_what_a_merge_s_resolution_writes_is_read(ada, make_repo):
    make_repo.commit(ada.engine, {"docs/m.md": "One.\n"})
    run_git(ada.engine, "switch", "-q", "-c", "side", "HEAD~1")
    make_repo.commit(ada.engine, {"docs/m.md": "Two.\n"})
    with pytest.raises(subprocess.CalledProcessError):
        run_git(ada.engine, "merge", "-q", "feat/pour")
    make_repo.commit(ada.engine, {"docs/m.md": f"One and two.\n{SENTENCE}\nby Ada\n"}, msg="merged")
    assert sorted(findings(ada)) == [("copied", "docs/m.md", 2), ("denied", "docs/m.md", 3)]
    make_repo.commit(ada.engine, {"docs/m.md": "One.\n"})   # taken out of the tree: still in the history
    assert {f[0] for f in findings(ada)} == {"copied", "denied"}


def test_another_project_that_lists_the_engine_is_compared_and_the_planning_repo_is_not(ada, make_repo):
    run_git(ada.brain, "init", "-q")
    (ada.brain / "sub").mkdir()
    (ada.brain / "plan.md").write_text(SENTENCE.replace("north", "south") + "\n", encoding="utf-8")
    run_git(ada.brain, "add", "plan.md")
    run_git(ada.brain, "commit", "-q", "-m", "plan")
    f = ada.brain / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace(
        "{root: ../orchard}", "{root: ../orchard, repos: [., ../engine]}") + "beds: {root: ./sub}\n"
        "typo: {root: ., access: raed}\n", encoding="utf-8")
    make_repo.commit(ada.engine, {"docs/new.md": SUBJECT + "\n",
                                  "docs/plan.md": " ".join(SENTENCE.replace("north", "south").split()[:12]) + "\n"})
    assert findings(ada) == [("copied", "docs/new.md", 1)]


def test_a_run_of_numbers_and_a_licence_say_nothing(ada, make_repo, capsys):
    (ada.orchard / "n.md").write_text(" ".join(map(str, range(30))) + "\n", encoding="utf-8")
    (ada.orchard / "LICENSE.md").write_text(SENTENCE.replace("north", "west") + "\n", encoding="utf-8")
    run_git(ada.orchard, "add", "-A")
    (ada.brain.parent / "attic").mkdir()
    make_repo.commit(ada.engine, {"a.py": f"X = {list(range(30))}\n",
                                  "LICENSE": " ".join(SENTENCE.replace("north", "west").split()[:12]) + "\n"})
    assert findings(ada) == []
    assert cli.main(["check", "--public", "--repo", str(ada.engine), "--history"]) == 0
    assert "private repos compared: 1 (1 folder(s) in no git checkout: not compared)" in capsys.readouterr().out


def test_a_frozen_store_fixture_is_not_compared(ada, make_repo):
    make_repo.commit(ada.engine, {"packages/brain/tests/fixtures/stores/v0.1.0/notes.md": SENTENCE + "\n"})
    assert findings(ada) == []


def test_the_branch_s_open_prs_are_read_by_gh(ada, monkeypatch):
    asked = []

    def run(argv, **kw):
        asked.append(argv)
        return subprocess.CompletedProcess(argv, 0, '[{"number": 7, "title": "Pour", "body": "é"}]'.encode("utf-8"), b"")
    monkeypatch.setattr(public.shutil, "which", lambda name: name)
    monkeypatch.setattr(public.subprocess, "run", run)
    assert GH_PRS(ada.engine, "acme/engine", "feat/pour") == [{"number": 7, "title": "Pour", "body": "é"}]
    assert asked[0][1:7] == ["pr", "list", "--repo", "acme/engine", "--head", "feat/pour"]
    monkeypatch.setattr(public.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 4, b"", b"login"))
    assert GH_PRS(ada.engine, "acme/engine", "feat/pour") is None
    monkeypatch.setattr(public.shutil, "which", lambda name: None)
    assert GH_PRS(ada.engine, "acme/engine", "feat/pour") is None


def test_a_body_on_stdin_is_read_as_utf8_whatever_the_console(ada, monkeypatch):
    from brain.commands import check
    text = "La clé de Zoé"
    monkeypatch.setattr(check.sys, "stdin", io.TextIOWrapper(io.BytesIO(text.encode("utf-8")), encoding="cp1252"))
    assert check._pr_text("-") == text


def test_a_private_repo_git_cannot_read_stops_the_check(ada, make_repo, capsys):
    make_repo.commit(ada.engine, {"docs/x.md": "Text.\n"})
    (ada.orchard / ".git" / "HEAD").write_text("broken\n", encoding="utf-8")
    assert cli.main(["check", "--public", "--repo", str(ada.engine), "--history"]) == 2
    assert "the private repos cannot be compared: orchard: git" in capsys.readouterr().out


def test_no_commit_to_push_compares_nothing(ada, monkeypatch):
    monkeypatch.setattr(privatecopy, "private_repos", lambda *a: 1 / 0)
    assert findings(ada) == []


def test_a_pr_that_gh_does_not_read_is_said(ada, make_repo, monkeypatch):
    make_repo.commit(ada.engine, {"docs/x.md": "Text.\n"})
    monkeypatch.setattr(public, "gh_prs", lambda *a: None)
    data = public.check(ada.engine, config.load(), history=True)
    assert any("--pr-body FILE checks them" in n for n in data["notes"]) and data["findings"] == []


@pytest.mark.parametrize("argv", [["check", "--pr-body", "b.md"], ["check", "--public", "--pr-body", "b.md"],
                                  ["check", "--public", "--history", "--pr-body", "missing.md"]])
def test_pr_body_goes_with_the_history(ada, tmp_path, monkeypatch, argv, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "b.md").write_text("Text.\n", encoding="utf-8")
    assert cli.main(argv) == 2
    assert "--pr-body" in capsys.readouterr().out


@pytest.mark.parametrize("slug,ok", [("acme/engine", False), ("ada/orchard", True)])
def test_the_merge_gate_reads_the_pr_s_text_the_same_way(ada, slug, ok):
    g = mergeready.Gate(7, slug, "0" * 40, "main")
    mergeready._public(g, {"title": "Pour slower", "body": f"Why.\n{SENTENCE}"}, config.load(), ada.engine, "origin")
    body = next(c for c in g.checks if c["check"] == "body")
    assert body["ok"] is ok and ("body line 2: 12 words or more of a document of orchard" in body["detail"]) is not ok


# --- the fixed lines of the engine's own renders, the same in every repo ------------------------------------------

def _readme(repo: str, title: str, what: str) -> str:
    """A README as brain docs render writes it, with no features and no quoted command."""
    return readme.render({"title": title, "what": what, "why": f"{title}, every day.", "start": [f"Open {repo}."]},
                         readme.Facts(repo), config.load().root)


def _matrix(repo: str, title: str, domain: str, is_public: bool) -> str:
    """A FEATURES.md as brain features render writes it, its one feature had: the same counts in both repos."""
    return features.render(features.build([[{"id": f"feat-{repo}-one", "type": "Feature", "status": "have",
                                             "title": title, "props": {"domain": domain}}]], [], repo),
                           repo, public=is_public)


@pytest.fixture
def rendered(ada, make_repo):
    """Ada's orchard with both generated files; the public engine has none on its main yet: a first push."""
    make_repo.commit(ada.orchard, {"README.md": _readme("orchard", "Orchard", SENTENCE),
                                   "FEATURES.md": _matrix("orchard", "Press the apples", "press", False)})
    return ada


def test_the_first_push_of_a_generated_readme_passes(rendered, make_repo, capsys):
    text = _readme("engine", "Engine", "A graph engine.")
    assert text.splitlines()[0] == readme.BANNER
    make_repo.commit(rendered.engine, {"README.md": text})
    assert findings(rendered) == []
    assert cli.main(["check", "--public", "--repo", str(rendered.engine), "--history"]) == 0
    assert "green: stamped" in capsys.readouterr().out


def test_the_first_push_of_a_generated_matrix_passes(rendered, make_repo):
    text = _matrix("engine", "Pour by weight", "pour", True)
    assert {features.LEGEND, features.DOMAIN_HEAD} <= set(text.splitlines())
    make_repo.commit(rendered.engine, {"FEATURES.md": text})
    assert findings(rendered) == []


def test_a_private_passage_beside_a_generated_line_is_refused(rendered, make_repo):
    make_repo.commit(rendered.engine, {"README.md": f"{readme.BANNER}\n{SENTENCE}\n",
                                       "FEATURES.md": f"{features.LEGEND}\n{SENTENCE}\n{features.DOMAIN_HEAD}\n"})
    assert sorted(findings(rendered)) == [("copied", "FEATURES.md", 2), ("copied", "README.md", 2)]


@pytest.mark.parametrize("line", [readme.BANNER, features.LEGEND, features.DOMAIN_HEAD])
@pytest.mark.parametrize("shape", ["{line} {text}", "{text} {line}"])
def test_a_private_passage_on_a_generated_line_is_refused(ada, make_repo, line, shape):
    """The orchard holds no generated file here: what is found is the passage, not the engine's line."""
    make_repo.commit(ada.engine, {"README.md": shape.format(line=line, text=SENTENCE) + "\n"})
    assert findings(ada) == [("copied", "README.md", 1)]


def test_a_line_that_is_not_exactly_the_banner_is_compared(rendered, make_repo):
    make_repo.commit(rendered.engine, {"README.md": readme.BANNER.replace("<!-- ", "").replace(" -->", "") + "\n"})
    assert findings(rendered) == [("copied", "README.md", 1)]


def test_every_other_check_still_reads_a_generated_line(rendered, make_repo):
    rendered.write(public={"deny": {"people": ["Ada"], "repos": ["readme.yaml"]}})
    make_repo.commit(rendered.engine, {"README.md": f"{readme.BANNER}\n"})
    assert findings(rendered) == [("denied", "README.md", 1)]


# --- a machine another registry names, before config.json hosts declares it --------------------------------------

@pytest.mark.parametrize("where", ["stream", "probe", "member", "permissions", "rule", "schedule", "memory", "self"])
def test_a_host_named_by_any_registry_is_denied(ada, make_repo, monkeypatch, where):
    make_repo.commit(ada.engine, {"tests/t.py": '"""Replayed on heron-07, a Linux host the app drives."""\n'})
    assert findings(ada) == []
    if where == "stream":
        ada.write(coordination={"stream": {"keys": {"heron-07": {"age": "age1x"}}}})
    elif where == "probe":
        ada.write(probes={"login": {"kind": "command", "machines": ["heron-07"]}})
    elif where == "member":
        (ada.brain / "members.yaml").write_text(
            "v: 1\npeople:\n- person_id: ada\n  keys:\n    signing: [{key: ssh-ed25519 x, machine: heron-07}]\n",
            encoding="utf-8")
    elif where == "permissions":
        (ada.brain / "permissions.yaml").write_text("v: 1\nmachines:\n  heron-07: {title: t}\n", encoding="utf-8")
    elif where == "rule":
        (ada.brain / "permissions.yaml").write_text("v: 1\nrules:\n- {allow: Read, machine: heron-07, why: w}\n",
                                                    encoding="utf-8")
    elif where == "schedule":
        f = ada.brain / "projects.yaml"
        f.write_text(f.read_text(encoding="utf-8").replace("orchard: {root: ../orchard}", (
            "orchard:\n  root: ../orchard\n  schedules:\n    pick: {command: check, at: '07:00', "
            "machines: [heron-07]}")), encoding="utf-8")
    elif where == "memory":
        run_git(ada.brain, "init", "-q")
        run_git(ada.brain, "commit", "-q", "--allow-empty", "-m", "c")
        run_git(ada.brain, "update-ref", "refs/remotes/origin/memory/heron-07/2026-01-02", "HEAD")
        denylist._MEMORY.clear()
    else:
        monkeypatch.setattr(denylist, "_this_machine", lambda: ["heron-07"])
    assert findings(ada) == [("denied", "tests/t.py", 1)]


def test_schedules_that_cannot_be_read_stop_the_check(ada, capsys):
    f = ada.brain / "projects.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("{root: ../orchard}",
                                                       "{root: ../orchard, schedules: jobs.yaml}"), encoding="utf-8")
    assert not any(t == "heron-07" for _, t in denylist.declared(config.load()))   # a file an old branch lacks: no stop
    (ada.orchard / "jobs.yaml").write_text("pick: [\n", encoding="utf-8")
    assert cli.main(["check", "--public", "--repo", str(ada.engine), "--history"]) == 2
    assert "the projects' schedules cannot be read" in capsys.readouterr().out
    (ada.orchard / "jobs.yaml").write_text("pick: {command: check, at: '07:00', machines: [heron-07]}\n",
                                           encoding="utf-8")
    assert ("hosts", "heron-07") in denylist.declared(config.load())


def test_memory_branches_git_cannot_read_stop_the_check_and_are_read_once_repaired(ada):
    run_git(ada.brain, "init", "-q")
    head = (ada.brain / ".git" / "HEAD").read_text(encoding="utf-8")
    (ada.brain / ".git" / "HEAD").write_text("broken\n", encoding="utf-8")
    denylist._MEMORY.clear()
    with pytest.raises(denylist.DeriveError, match="memory branches"):
        denylist.declared(config.load())
    (ada.brain / ".git" / "HEAD").write_text(head, encoding="utf-8")
    denylist.declared(config.load())


def test_a_generic_host_name_is_no_private_one(ada, monkeypatch):
    monkeypatch.setattr(denylist, "_this_machine", lambda: ["Desktop"])
    assert not any(src == "hosts" for src, _ in denylist.declared(config.load()))
