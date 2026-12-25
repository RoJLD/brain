"""brain.drawings: a screen sheet's validated drawing (check screen.drawing, a signal) and an item's mockup nobody
compared, said when the item closes."""

import hashlib
import json

import pytest
from conftest import run_git

from brain import audit, cli, closing, drawings, inventory

DRAWN, BUILT = b"\x89PNG the drawing", b"\x89PNG the screen"
FILES = {"screens/maquettes/a.png": DRAWN, "screens/compares/a.png": BUILT}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sheet(status="ok", **drawing) -> dict:
    whole = {"source": "https://example.org/drawing", "approved": {"by": "Ada", "on": "2030-01-01"},
             "views": {"computer": {"image": "screens/maquettes/a.png", "sha256": _sha(DRAWN)}}, "gaps": [],
             "compared": {"on": "2030-01-02", "by": "Ada", "verdict": "accepted", "views": {"computer": {
                 "drawing": _sha(DRAWN), "image": "screens/compares/a.png", "sha256": _sha(BUILT)}}}}
    whole.update(drawing)
    return {"v": 0, "id": "a", "status": status, "drawing": {k: v for k, v in whole.items() if v is not None}}


def _said(doc, files=FILES) -> str:
    return "; ".join(drawings.problems(doc, files.get))


def test_a_screen_compared_and_accepted_says_nothing():
    assert _said(_sheet()) == ""
    assert _said(_sheet(gaps=[{"id": "light", "what": "the stage lights"}])) == ""   # accepted with its gaps listed


@pytest.mark.parametrize("change, said", [
    ({"gaps": None}, "is not listed"),
    ({"gaps": ["the lights"]}, "a list of {id, what}"),
    ({"compared": None}, "never put beside its drawing"),
    ({"views": {}}, "no picture in the repo"),
    ({"views": {"computer": {"image": "screens/maquettes/gone.png", "sha256": _sha(DRAWN)}}}, "is not in the repo"),
    ({"views": {"computer": {"image": "screens/maquettes/a.png"}}}, "needs an image"),
    ({"views": {"computer": {"image": "screens/maquettes/a.png", "sha256": "0" * 64}}}, "drawing changed since"),
])
def test_what_is_missing_is_said(change, said):
    assert said in _said(_sheet(**change))


def test_a_session_s_comparison_is_not_an_acceptance():
    done = _sheet()["drawing"]["compared"]
    assert "not accepted by a person" in _said(_sheet(compared={**done, "verdict": "proposed"}))
    assert "is one of proposed, accepted" in _said(_sheet(compared={**done, "verdict": "fine"}))
    assert "nobody named" in _said(_sheet(compared={**done, "by": ""}))


def test_the_code_that_draws_the_screen_voids_the_comparison_when_it_changes():
    done, files = _sheet()["drawing"]["compared"], {**FILES, "web/a.js": b"draw()\r\n"}
    same = {"web/a.js": _sha(b"draw()\n")}   # hashed with LF line ends: a Windows checkout says the same
    assert _said(_sheet(compared={**done, "drawn": same}), files) == ""
    late = _sheet(compared={**done, "drawn": {"web/a.js": "0" * 64}})
    assert "changed since it was compared: web/a.js" in _said(late, files)
    assert "web/gone.js" in _said(_sheet(compared={**done, "drawn": {"web/gone.js": "0" * 64}}), files)
    assert _said(_sheet(compared={**done, "drawn": "0f3a"}), files) == ""   # another shape: not ours to read


def test_a_view_nobody_compared_is_said():
    views = {**_sheet()["drawing"]["views"], "phone": {"image": "screens/maquettes/a.png", "sha256": _sha(DRAWN)}}
    assert _said(_sheet(views=views)) == "phone: not compared"


def test_a_screen_is_asked_only_what_its_status_calls_for():
    assert _said(_sheet("redo", compared=None)) == ""
    assert "is not listed" in _said(_sheet("redo", gaps=None, compared=None))
    assert _said(_sheet("written", gaps=None, compared=None)) == ""
    assert _said({"v": 0, "status": "missing"}) == ""
    assert "which drawing" in _said({"v": 0, "status": "ok"})


def test_a_screen_without_a_drawing_says_why_and_another_version_is_left():
    assert _said({"v": 0, "status": "ok", "drawing": {"none": "a page of the browser"}}) == ""
    assert "says why" in _said({"v": 0, "status": "ok", "drawing": {"none": ""}})
    assert _said({"v": 1, "status": "ok"}) == ""
    assert drawings.of_text("{", FILES.get) == ["it is not JSON"]


def test_a_malformed_sheet_is_said_never_raised():
    for bad in ("x", 3, [], {"views": "x"}, {"views": {"computer": "x"}, "compared": {"views": "x"}, "gaps": 1},
                {"views": {"computer": {"image": 3, "sha256": 4}}, "compared": "x"}):
        assert _said({"v": 0, "status": "ok", "drawing": bad})
    assert drawings.problems([], FILES.get) == []


def test_a_sheet_nested_past_the_parser_s_depth_is_said_never_raised():
    deep = "[" * 200_000 + "]" * 200_000
    assert drawings.of_text(deep, FILES.get) == ["it is nested too deep to be read"]


def test_a_sheet_or_a_file_past_the_cap_is_said_and_not_read():
    assert "characters, not read" in drawings.of_text(" " * (drawings.SHEET_MAX + 1), FILES.get)[0]

    def read(path):
        if path in ("screens/maquettes/a.png", "web/a.js"):
            raise drawings.TooBig(path)
        return FILES.get(path)
    done = {**_sheet()["drawing"]["compared"], "drawn": {"web/a.js": "0" * 64}}
    assert drawings.problems(_sheet(compared=done), read) == [
        "drawing computer: screens/maquettes/a.png is over 32 MiB, not read",
        "what draws the screen is over 32 MiB, not read: web/a.js"]


def test_a_picture_kept_in_git_lfs_is_judged_by_its_pointer():
    """The full audit reads the commit's blob, git-lfs's pointer: its oid is the picture's sha256."""
    def pointer(data):
        return f"version https://git-lfs.github.com/spec/v1\noid sha256:{_sha(data)}\nsize {len(data)}\n".encode()
    kept = {path: pointer(data) for path, data in FILES.items()}
    assert _said(_sheet(), kept) == ""
    late = {**kept, "screens/maquettes/a.png": pointer(b"\x89PNG another drawing")}
    assert "not the picture its sha256 names" in _said(_sheet(), late)
    odd = {**kept, "screens/maquettes/a.png": b"version https://git-lfs.github.com/spec/v1\nsize 3\n"}
    assert "not the picture its sha256 names" in _said(_sheet(), odd)   # a pointer that names no picture


def test_a_code_file_that_quotes_a_pointer_is_hashed_as_it_is():
    done = _sheet()["drawing"]["compared"]
    code = f"version https://git-lfs.github.com/spec/v1\noid sha256:{_sha(b'x')}\n".encode() + b"#" * 2000
    assert _said(_sheet(compared={**done, "drawn": {"web/a.js": _sha(code)}}), {**FILES, "web/a.js": code}) == ""


def test_only_the_sheets_of_the_folder_are_read():
    assert drawings.sheets(["screens/b.screen.json", "screens/a.screen.json", "screens/old/c.screen.json",
                            "screens/jeux.json", "web/screens/d.screen.json"]) == ["screens/a.screen.json",
                                                                                   "screens/b.screen.json"]


@pytest.fixture
def lab(make_repo, tmp_path, monkeypatch):
    repo = make_repo("lab", {"README.md": "# lab\n", "screens/a.screen.json": json.dumps(_sheet()),
                             "screens/b.screen.json": json.dumps({"v": 0, "id": "b", "status": "ok"})})
    for path, data in FILES.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_bytes(data)
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "pictures")
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"demo: {{root: {repo.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return repo


def test_the_audit_signals_the_screens_and_counts_no_debt(lab, capsys):
    cli.main(["--project", "demo", "audit", "--json"])
    repo = json.loads(capsys.readouterr().out)["projects"][0]["repos"][0]
    found = [f for f in repo["findings"] if f["check"] == "screen.drawing"]
    assert [(f["unit"], f["severity"]) for f in found] == [("screens/b.screen.json", "info")]
    cli.main(["--project", "demo", "audit"])
    assert "signal screen.drawing 1 screen(s)" in capsys.readouterr().out
    assert audit.CHECKS["screen.drawing"].severity == "info" and audit.RULESET >= 16


def test_the_full_audit_never_reads_a_picture_past_the_cap(lab, monkeypatch, capsys):
    """By the size git gives; the scout, which reads each touched file for itself, judges by the disk's."""
    monkeypatch.setattr(drawings, "FILE_MAX", 5)
    monkeypatch.setattr(inventory, "_BLOBS", {})   # else a picture another test read is known already
    cli.main(["--project", "demo", "audit", "--json"])
    repo = json.loads(capsys.readouterr().out)["projects"][0]["repos"][0]
    why = {f["unit"]: f["why"] for f in repo["findings"] if f["check"] == "screen.drawing"}
    assert "maquettes/a.png is over" in why["screens/a.screen.json"]
    assert not set(FILES.values()) & set(inventory._BLOBS.values())
    run_git(lab, "checkout", "-q", "-b", "feature")
    (lab / "screens/maquettes/a.png").write_bytes(b"\x89PNG another drawing")
    (lab / "screens/a.screen.json").write_text(json.dumps(_sheet("ok", gaps=None)), encoding="utf-8")
    cli.main(["audit", "--diff", "--repo-dir", str(lab), "--json"])
    (mine,) = [f for f in json.loads(capsys.readouterr().out)["findings"] if f["check"] == "screen.drawing"]
    assert "maquettes/a.png is over" in mine["why"]


def test_the_scout_says_it_on_a_touched_sheet_and_asks_for_nothing(lab, capsys):
    run_git(lab, "checkout", "-q", "-b", "feature")
    (lab / "screens/maquettes/a.png").write_bytes(b"\x89PNG another drawing")
    (lab / "screens/a.screen.json").write_text(json.dumps(_sheet("ok", gaps=None)), encoding="utf-8")
    cli.main(["audit", "--diff", "--repo-dir", str(lab), "--json"])
    data = json.loads(capsys.readouterr().out)
    mine = [f for f in data["findings"] if f["check"] == "screen.drawing"]
    assert [(f["unit"], f["tag"]) for f in mine] == [("screens/a.screen.json", "info")]   # b is not touched
    assert "not the picture its sha256 names" in mine[0]["why"] and "is not listed" in mine[0]["why"]
    assert not [f for f in data["findings"] if f["tag"] in ("NEW", "LEFT") and f["check"] == "screen.drawing"]


def test_an_item_with_a_mockup_nobody_compared_says_so_when_it_closes():
    node = {"id": "wi-a", "props": {"mockup": "https://example.org/drawing"}}
    assert "wi-a has a mockup" in drawings.close_note(node)
    for key in ("mockup_compared", "mockup_gaps"):
        assert drawings.close_note({"id": "wi-a", "props": {**node["props"], key: "2030-01-02 Ada"}}) == ""
    assert drawings.close_note({"id": "wi-a", "props": {}}) == drawings.close_note(None) == ""


def test_brain_close_and_brain_item_close_print_the_line(tmp_path, capsys):
    store = tmp_path / "brain" / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text("node_types: [WorkItem]\nedge_types: [part_of]\nstatuses: [doing, done]\n",
                                       encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(
        '- {id: wi-a, type: WorkItem, status: doing, title: "A screen", props: {mockup: "https://example.org/d"}}\n',
        encoding="utf-8")
    pr = closing.PR("demo", 7, "The screen", "", "MERGED", "2030-01-05T12:00:00Z", "feat/a", ())
    p = closing.plan(store, "wi-a", pr, None)
    assert "wi-a has a mockup" in p.drawing and not p.problems and p.drawing in closing.render(p)
    assert cli.main(["--root", str(tmp_path / "brain"), "item", "close", "wi-a", "--pr", "demo #7"]) == 0
    assert "wi-a has a mockup" in capsys.readouterr().out
