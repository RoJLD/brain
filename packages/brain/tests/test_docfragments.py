"""Doc fragments (brain.docfragments, wi-brain-engine-hot-files; docs/formats.md, « Doc fragments »): a document's
list kept as a folder of one file per entry, the region assembled by ``brain doc-fragments --write`` and checked by
``brain doc-fragments``; two PRs that each add an entry merge without a conflict."""

import json
import subprocess
from pathlib import Path

import pytest

from brain import cli, docfragments

ENGINE = Path(__file__).resolve().parents[3]


def _doc(tmp: Path, body: str, frags: dict[str, str], folder: str = "frags") -> Path:
    for name, text in frags.items():
        f = tmp / folder / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    doc = tmp / "README.md"
    doc.write_text(body, encoding="utf-8")
    return doc


def test_the_engines_own_documents_are_their_fragments():
    """The drift check, run by the engine's suite in CI: every region of the engine's documents is what its folder
    assembles (brain doc-fragments --write puts one right)."""
    found, errors = docfragments.scan(ENGINE)
    assert errors == []
    names = {(r.doc.name, r.folder.name) for r in found}
    assert {("README.md", "readme-reading"), ("formats.md", "formats-table")} <= names
    assert [f"{r.doc}:{r.line}" for r in found if r.stale] == [], "brain doc-fragments --write"


def test_head_fragments_by_name_and_tail(tmp_path):
    doc = _doc(tmp_path, "# T\n\n<!-- fragments: frags -->\nold\n<!-- /fragments -->\n\nafter\n",
               {"_head.md": "```\n", "b.md": "brain b\n  more\n", "a.md": "brain a\n\n\n", "_tail.md": "```\n",
                "notes.txt": "not a fragment"})
    [r], errors = docfragments.regions(doc, tmp_path)
    assert errors == [] and r.stale and r.fragments == 2
    assert r.want == ["```", "brain a", "brain b", "  more", "```"]
    assert docfragments.write([r]) == [doc]
    assert doc.read_text(encoding="utf-8") == ("# T\n\n<!-- fragments: frags -->\n```\nbrain a\nbrain b\n  more\n```\n"
                                               "<!-- /fragments -->\n\nafter\n")
    [r], _ = docfragments.regions(doc, tmp_path)
    assert not r.stale


def test_blank_puts_a_blank_line_between_fragments(tmp_path):
    doc = _doc(tmp_path, "<!-- fragments: frags blank -->\n<!-- /fragments -->\n",
               {"x.md": "**X** one.\n", "y.md": "**Y** two.\n"})
    [r], _ = docfragments.regions(doc, tmp_path)
    assert r.want == ["**X** one.", "", "**Y** two."]


def test_a_marker_in_a_code_fence_is_an_example(tmp_path):
    doc = _doc(tmp_path, "```text\n<!-- fragments: nowhere -->\n<!-- /fragments -->\n```\n", {})
    assert docfragments.regions(doc, tmp_path) == ([], [])


@pytest.mark.parametrize("body,frags,error", [
    ("<!-- fragments: frags -->\nx\n", {"a.md": "a"}, "has no end"),
    ("x\n<!-- /fragments -->\n", {}, "with no start"),
    ("<!-- fragments: frags sorted -->\n<!-- /fragments -->\n", {"a.md": "a"}, "not a word of doc-fragments/v1"),
    ("<!-- fragments: missing -->\n<!-- /fragments -->\n", {}, "no such folder"),
    ("<!-- fragments: frags -->\n<!-- /fragments -->\n", {"_head.md": "h"}, "no fragment"),
    ("<!-- fragments: ../../out -->\n<!-- /fragments -->\n", {}, "outside the repository"),
    ("<!-- fragments: frags -->\n<!-- fragments: frags -->\n<!-- /fragments -->\n", {"a.md": "a"}, "inside another"),
    ("<!-- fragments: frags -->\n<!-- /fragments -->\n", {"a.md": "a\n<!-- /fragments -->\n"}, "holds a fragments"),
])
def test_a_wrong_marker_or_folder_is_refused(tmp_path, body, frags, error):
    doc = _doc(tmp_path, body, frags)
    _, errors = docfragments.regions(doc, tmp_path)
    assert any(error in e for e in errors), errors


def test_crlf_is_kept(tmp_path):
    doc = _doc(tmp_path, "", {"a.md": "a\r\n"})
    doc.write_bytes(b"<!-- fragments: frags -->\r\nold\r\n<!-- /fragments -->\r\n")
    [r], _ = docfragments.regions(doc, tmp_path)
    docfragments.write([r])
    assert doc.read_bytes() == b"<!-- fragments: frags -->\r\na\r\n<!-- /fragments -->\r\n"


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
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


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
