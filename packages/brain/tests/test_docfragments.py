"""Doc fragments (brain.docfragments, wi-brain-engine-hot-files; docs/formats.md, « Doc fragments »): a document's
list kept as a folder of one file per entry, the region assembled and checked (the command's own tests:
tests/test_doc_fragments.py)."""

import os
from pathlib import Path

import pytest

from brain import docfragments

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


def test_a_bom_is_read_off_alike_and_the_documents_put_back(tmp_path):
    """A fragment or a frame saved with a byte-order mark brings no U+FEFF into the document: every file is read one
    way, so the check sees what --write writes (review of wi-brain-engine-hot-files)."""
    doc = _doc(tmp_path, "", {"_head.md": "", "a.md": ""})
    (tmp_path / "frags" / "_head.md").write_bytes(b"\xef\xbb\xbf```\n")
    (tmp_path / "frags" / "a.md").write_bytes(b"\xef\xbb\xbfbrain a\n")
    doc.write_bytes(b"\xef\xbb\xbf# T\n<!-- fragments: frags -->\n```\nbrain a\n<!-- /fragments -->\n")
    [r], errors = docfragments.regions(doc, tmp_path)
    assert errors == [] and not r.stale and r.want == ["```", "brain a"]
    assert all("\ufeff" not in line for line in r.want)
    doc.write_bytes(b"\xef\xbb\xbf# T\n<!-- fragments: frags -->\nold\n<!-- /fragments -->\n")
    [r], _ = docfragments.regions(doc, tmp_path)
    docfragments.write([r])
    assert doc.read_bytes() == b"\xef\xbb\xbf# T\n<!-- fragments: frags -->\n```\nbrain a\n<!-- /fragments -->\n"


def test_a_lone_cr_is_split_alike_by_the_check_and_the_writer(tmp_path):
    """A lone CR before a region: the check and --write split the lines the same way, so the end marker stays
    (review of wi-brain-engine-hot-files)."""
    doc = _doc(tmp_path, "", {"a.md": "a\n"})
    doc.write_bytes(b"x\ry\n<!-- fragments: frags -->\nold\n<!-- /fragments -->\nafter\n")
    [r], _ = docfragments.regions(doc, tmp_path)
    docfragments.write([r])
    text = doc.read_bytes().decode("utf-8")
    assert "<!-- /fragments -->\nafter" in text
    [r], errors = docfragments.regions(doc, tmp_path)
    assert errors == [] and not r.stale


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symbolic links here")
@pytest.mark.parametrize("name", ["b.md", "_head.md"])
def test_a_fragment_that_is_a_symbolic_link_is_refused(tmp_path, name):
    """A link would bring a file from outside the folder (outside the repository) into the document."""
    outside = tmp_path / "outside.md"
    outside.write_text("a secret line\n", encoding="utf-8")
    doc = _doc(tmp_path / "repo", "<!-- fragments: frags -->\n<!-- /fragments -->\n", {"a.md": "a\n"})
    try:
        (tmp_path / "repo" / "frags" / name).symlink_to(outside)
    except OSError:
        pytest.skip("symbolic links not allowed here")
    [r], errors = docfragments.regions(doc, tmp_path / "repo")
    assert any("a symbolic link, refused" in e for e in errors), errors
    assert not any("secret" in line for line in r.want)
