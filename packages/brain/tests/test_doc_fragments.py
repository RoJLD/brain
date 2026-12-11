"""``brain doc-fragments`` (brain.commands.doc_fragments, wi-brain-engine-hot-files): the check's exit codes, --write,
--json, a document asked that does not exist; two PRs that each add an entry merge without a conflict."""

import json
import subprocess
from pathlib import Path

from brain import cli


def test_the_command_checks_writes_and_refuses(make_repo, capsys):
    repo = make_repo("docs", {"README.md": "<!-- fragments: f -->\n<!-- /fragments -->\n", "f/a.md": "a\n",
                              "other.md": "no region\n"})
    assert cli.main(["doc-fragments", "--repo-dir", str(repo)]) == 1
    assert "stale" in capsys.readouterr().err
    assert cli.main(["doc-fragments", "--repo-dir", str(repo), "--write"]) == 0
    capsys.readouterr()
    assert cli.main(["doc-fragments", "--repo-dir", str(repo), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["format"] == "doc-fragments/v1" and data["regions"][0]["fragments"] == 1
    (repo / "f" / "_head.md").write_text("h\n", encoding="utf-8")
    (repo / "README.md").write_text("<!-- fragments: f odd -->\n<!-- /fragments -->\n", encoding="utf-8")
    assert cli.main(["doc-fragments", "--repo-dir", str(repo), "--write"]) == 1
    assert "nothing written" in capsys.readouterr().err
    assert cli.main(["doc-fragments", str(repo / "nope.md")]) == 2


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=60)


def test_two_branches_that_each_add_an_entry_merge_without_a_conflict(make_repo, capsys):
    """LC-1's measure: the old list conflicted whenever two PRs appended to it; two fragments named after their
    subject land apart, both documents regenerated merge as git merges them, and the merge is the assembly."""
    entries = {f"f/{n}.md": f"brain {n}\n" for n in ("adr-show", "graph-export", "item-show", "spec-show")}
    repo = make_repo("docs", {"README.md": "# R\n\n<!-- fragments: f -->\n<!-- /fragments -->\n\nend\n", **entries})
    assert cli.main(["doc-fragments", "--repo-dir", str(repo), "--write"]) == 0
    make_repo.commit(repo, msg="regions")
    _git(repo, "checkout", "-q", "-b", "a")
    make_repo.write(repo, {"f/graph-split.md": "brain graph split\n"})
    assert cli.main(["doc-fragments", "--repo-dir", str(repo), "--write"]) == 0
    make_repo.commit(repo, msg="a")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "checkout", "-q", "-b", "b")
    make_repo.write(repo, {"f/wave-retro.md": "brain wave retro\n"})
    assert cli.main(["doc-fragments", "--repo-dir", str(repo), "--write"]) == 0
    make_repo.commit(repo, msg="b")
    merged = _git(repo, "merge", "-q", "--no-edit", "a")
    assert merged.returncode == 0, merged.stdout + merged.stderr
    capsys.readouterr()
    assert cli.main(["doc-fragments", "--repo-dir", str(repo)]) == 0
    assert "brain graph split\nbrain item-show" in (repo / "README.md").read_text(encoding="utf-8")
