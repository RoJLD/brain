"""wi-brain-yaml-fast-load: every YAML read of the engine goes through one helper (research_graph.yamlio: libyaml and
a per-process memo), and the git answers a command asks again and again are kept."""

import re
import subprocess
from pathlib import Path

import brain
from brain import graph, paths
from conftest import run_git

SRC = Path(brain.__file__).resolve().parent


def test_no_module_parses_yaml_on_its_own():
    """The pure-Python loader is never called directly (cli.py's two DDR file reads are left to the shared file's
    owner): graph.load_yaml, load_yaml_file and load_yaml_all are the only ways in."""
    bad = []
    for f in sorted(SRC.glob("*.py")):
        if f.name == "cli.py":
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\bsafe_load(_all)?\(|yaml\.load\(|CSafeLoader", line):
                bad.append(f"{f.name}:{i}: {line.strip()}")
    assert not bad, bad


def test_a_research_graph_older_than_the_engine_still_loads(monkeypatch):
    """Only the reader that asks for a date kept as text needs the loader that knows it."""
    from research_graph import yamlio
    real = yamlio.loads
    monkeypatch.setattr(yamlio, "loads", lambda text: real(text))
    assert graph.load_yaml("- {id: wi-a}\n") == [{"id": "wi-a"}]


def test_a_store_file_is_a_fresh_copy_each_time(tmp_path):
    f = tmp_path / "work.yaml"
    f.write_text("- {id: wi-a, status: todo}\n", encoding="utf-8")
    one = graph.load_yaml_list(f)
    one[0]["status"] = "changed"
    assert graph.load_yaml_list(f) == [{"id": "wi-a", "status": "todo"}]
    assert graph.load_yaml_all("a: 1\n---\nb: 2\n") == [{"a": 1}, {"b": 2}]


def test_the_main_checkout_is_asked_once(git_repo, tmp_path, monkeypatch):
    calls = []
    real = subprocess.run

    def spy(cmd, *a, **kw):
        calls.append(cmd)
        return real(cmd, *a, **kw)

    monkeypatch.setattr(paths.subprocess, "run", spy)
    monkeypatch.setattr(paths, "_mine", lambda *found: True)   # a CI runner's folders belong to its group, not to it
    sub = git_repo / "notes"
    assert paths.main_checkout(sub) == git_repo.resolve() and calls == []   # a plain checkout: read, git not asked
    monkeypatch.setattr(paths, "_MAIN", {})
    run_git(git_repo, "config", "extensions.worktreeConfig", "true")        # a shape the files leave to git
    calls.clear()
    assert paths.main_checkout(sub) == paths.main_checkout(sub) == git_repo.resolve()
    assert len(calls) == 1                                                  # asked once, its answer kept
    plain = tmp_path / "not-yet-a-repo"
    plain.mkdir()
    assert paths.main_checkout(plain) is None
    subprocess.run(["git", "init", "-q", str(plain)], check=True)
    assert paths.main_checkout(plain) == plain.resolve()   # None was not kept


def test_main_checkouts_asks_side_by_side_with_main_checkouts_answers(git_repo, tmp_path, monkeypatch):
    calls = []
    real = subprocess.run

    def spy(cmd, *a, **kw):
        calls.append(cmd)
        return real(cmd, *a, **kw)

    monkeypatch.setattr(paths.subprocess, "run", spy)
    plain = tmp_path / "plain"
    plain.mkdir()
    sub = git_repo / "src"
    sub.mkdir(exist_ok=True)
    dirs = [git_repo / "notes", plain, sub, git_repo / "notes", tmp_path / "missing"]
    got = paths.main_checkouts(dirs)
    assert list(got) == [str(d) for d in dict.fromkeys(dirs)]   # each folder once, in its order
    assert got == {str(d): paths.main_checkout(d) for d in dirs}
    assert got[str(sub)] == git_repo.resolve() and got[str(plain)] is None
    asked = len(calls)
    assert paths.main_checkouts([git_repo / "notes", sub]) == {str(git_repo / "notes"): git_repo.resolve(),
                                                              str(sub): git_repo.resolve()}
    assert len(calls) == asked   # kept for the process, as main_checkout keeps them
