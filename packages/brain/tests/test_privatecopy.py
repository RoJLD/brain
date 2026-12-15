"""The public check on the two leaks it let through (wi-brain-public-check-host-and-private-text), with invented data: a
machine named in a registry but not yet in config.json hosts (brain.denylist), and a private repo's commit subjects
copied as test fixtures, a sentence of its documents in a message or a PR body (brain.privatecopy). Owner Ada: her
brain, her private orchard, her public engine acme/engine."""

import json

import pytest
from brain import cli, config, denylist, mergeready, privatecopy, public
from conftest import run_git

SUBJECT = "Pruning ladder: the tall row is ORD-031, not ORD-029 (the cider lot holds 029)"
SENTENCE = ("The north gate stays shut from October to March, since the deer found the young pear trees "
            "behind the old press.")
SHORT = "Water the pears"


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
    monkeypatch.setattr(denylist, "_this_machine", lambda: [])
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
    assert sorted(findings(ada)) == [("copied", "<message>", 3), ("copied", "docs/a.md", 4)]
    body = tmp_path / "body.md"
    body.write_text(f"Fixes the pour.\n\n{SENTENCE}\n", encoding="utf-8")
    run_git(ada.engine, "update-ref", "refs/remotes/origin/feat/pour", "HEAD")   # the commits pushed: the body is left
    assert findings(ada, pr_body=body.read_text(encoding="utf-8")) == [("copied", "<PR body>", 3)]
    assert cli.main(["check", "--public", "--repo", str(ada.engine), "--history", "--pr-body", str(body)]) == 1
    assert "<PR body>:3: copied: 12 words or more of a document of orchard" in capsys.readouterr().out
    monkeypatch.setattr(public, "gh_prs", lambda repo, slug, branch: [
        {"number": 7, "title": "Pour slower", "body": f"Why.\n{SENTENCE}\nby Ada"}] if branch == "feat/pour" else [])
    assert sorted(findings(ada)) == [("copied", "<PR 7>", 2), ("denied", "<PR 7>", 3)]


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


def test_a_generic_host_name_is_no_private_one(ada, monkeypatch):
    monkeypatch.setattr(denylist, "_this_machine", lambda: ["Desktop"])
    assert not any(src == "hosts" for src, _ in denylist.declared(config.load()))
