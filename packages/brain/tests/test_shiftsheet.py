"""A shift's data and its sheet say the same thing (brain.shiftsheet, brain shift check; docs/shift.md): a sound shift is
accepted, by its front matter and by a file beside a frozen sheet; each known defect alone is refused, and named."""

import hashlib
import json
from pathlib import Path

import pytest
import yaml
from brain import cli, schema, shiftsheet

FIXTURES = Path(__file__).parent / "fixtures" / "formats" / "shift" / "v1"

SHEET = """\
# Move the lab's database

## Before

## Block 0 — look, change nothing

```sh
# Block 9: a comment of a script, no heading
echo look
```

## Block 1: copy (about 15 min)

## Block 2 (the proof)

### Block back-1: put the old disk back
"""


def data(**over) -> dict:
    return {"v": 1, "id": "lab-db-move", "title": "Move the lab's database", "class": "heavy",
            "requires": ["ada", "lab-pc"], "touches": ["lab-db"], "watch_h": 0, "after": [], "tz": "Europe/Paris",
            "forbidden": ["02:30-05:30"],
            "steps": [{"id": "block-0", "min": None, "stop": True},
                      {"id": "block-1", "min": 15, "stop": False, "wait_min": 15},
                      {"id": "block-2", "min": 5, "stop": True}],
            "outside": ["Block back-1"],
            "conditions": [{"probe": "node_ready", "arg": "lab-pc"}, {"human": "the old disk is unplugged"}],
            "frozen": [], "act": None, "repo": None, **over}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def front(tmp_path, d: dict, sheet: str = SHEET) -> Path:
    f = tmp_path / "sheet.md"
    f.write_bytes(f"---\n{yaml.safe_dump(d)}---\n{sheet}".encode())
    return f


def beside(tmp_path, d: dict, sheet: str = SHEET) -> Path:
    (tmp_path / "frozen.md").write_bytes(sheet.encode())
    f = tmp_path / "data.yaml"
    f.write_text(yaml.safe_dump({"sheet": {"file": "frozen.md", "sha256": sha(sheet)}, **d}), encoding="utf-8")
    return f


# --- accepted ---

@pytest.mark.parametrize("where", [front, beside])
def test_a_sound_shift_is_accepted(tmp_path, where):
    rep = shiftsheet.check(where(tmp_path, data()))
    assert (rep.errors, rep.notes, rep.id, rep.steps) == ([], [], "lab-db-move", 3)
    assert rep.unknown_min == ["block-0"]     # said, never guessed


def test_crlf_and_a_byte_order_mark_change_nothing(tmp_path):
    f = front(tmp_path, data())
    f.write_bytes(b"\xef\xbb\xbf" + f.read_bytes().replace(b"\n", b"\r\n"))
    assert shiftsheet.check(f).errors == []


def test_a_sheet_of_another_language_and_a_step_named_by_its_heading(tmp_path):
    sheet = "## Bloc B2 à-blanc (~3 min)\n## Bloc B2 : LA COUPURE\n## Déroulé\n"
    d = data(block_word="Bloc", outside=[],
             steps=[{"id": "bloc-b2-a-blanc", "min": 3, "stop": True}, {"id": "bloc-b2", "min": 10, "stop": False},
                    {"id": "the-end", "heading": "Déroulé", "min": None, "stop": True}])
    assert shiftsheet.check(front(tmp_path, d, sheet)).errors == []


def test_the_frozen_files_are_hashed(tmp_path):
    (tmp_path / "move.sh").write_bytes(b"echo move\n")
    good = data(frozen=[{"file": "move.sh", "sha256": sha("echo move\n")}])
    assert shiftsheet.check(front(tmp_path, good)).errors == []


# --- refused: one known defect each ---

STEPS = data()["steps"]
REPO = {"base": "abc1234", "branch": "feat/db", "head": "def5678", "paths": ["charts/db/**"]}
DEFECTS = {
    "a branch with no head": (dict(repo={**REPO, "head": None}), "repo: branch and head go together"),
    "a head with no branch": (dict(repo={**REPO, "branch": None}), "repo: branch and head go together"),
    "a branch that is an option": (dict(repo={**REPO, "branch": "--upload-pack=x"}), "shift.repo.branch"),
    "a step with no heading": (dict(steps=[*STEPS, {"id": "block-3", "min": 1, "stop": True}]),
                               "step block-3: no heading of the sheet"),
    "a block with no step": (dict(steps=[STEPS[0], STEPS[2]]), "block 'Block 1: copy (about 15 min)' of the sheet"),
    "a way back not declared": (dict(outside=[]), "block 'Block back-1: put the old disk back' of the sheet"),
    "outside names nothing": (dict(outside=["Block back-1", "Block back-2"]), "outside 'Block back-2': no heading"),
    "two steps on one heading": (dict(steps=[*STEPS, {"id": "again", "heading": "Block 2", "min": 1, "stop": True}]),
                                 "step again: the heading 'Block 2 (the proof)' is already step block-2's"),
    "a heading named too shortly": (dict(steps=[{**STEPS[0], "heading": "Block"}, *STEPS[1:]]),
                                    "step block-0: 4 headings of the sheet"),
    "a step twice": (dict(steps=[STEPS[0], *STEPS]), "steps: block-0 is there twice"),
    "no stop at the end": (dict(steps=[*STEPS[:2], {**STEPS[2], "stop": False}]), "steps: block-2 is the last one"),
    "a frozen file that is not there": (dict(frozen=[{"file": "gone.sh", "sha256": "0" * 64}]),
                                        "frozen gone.sh: cannot be read"),
    "a hash cut short": (dict(frozen=[{"file": "move.sh", "sha256": "dce936c562c7b8d4"}]),
                         "shift.frozen[0].sha256: its value (16 character(s))"),
    "a command as a condition": (dict(conditions=[{"command": "rm -rf /"}]), "'command' is no key of a condition"),
    "a command beside a probe": (dict(conditions=[{"probe": "p", "run": "x"}]), "'run' is no key of a condition"),
    "a command as a probe": (dict(conditions=[{"probe": "kubectl get nodes"}]), "shift.conditions[0].probe"),
    "a command as an arg": (dict(conditions=[{"probe": "p", "arg": "x; reboot"}]), "shift.conditions[0].arg"),
    "a probe and a person": (dict(conditions=[{"probe": "p", "human": "x"}]), "one of probe and human"),
    "an arg with no probe": (dict(conditions=[{"arg": "a", "human": "x"}]), "arg goes with probe"),
    "an empty range": (dict(forbidden=["02:30-02:30"]), "starts and ends at the same time"),
    "after itself": (dict(after=[{"shift": "lab-db-move", "delay_h": 1}]), "the shift comes after itself"),
    "nothing touched": (dict(touches=[]), "shift.touches: fewer than 1 items"),
    "a newer brain's": (dict(v=2), "is written by brain >"),
    "a sheet named by its front matter": (dict(sheet={"file": "x.md", "sha256": "0" * 64}), "leave it out"),
}


@pytest.mark.parametrize("name", DEFECTS)
@pytest.mark.parametrize("mode", [schema.READ, schema.STRICT])
def test_each_known_defect_is_refused(tmp_path, name, mode):
    over, said = DEFECTS[name]
    errors = shiftsheet.check(front(tmp_path, data(**over)), mode).errors
    assert any(said in e for e in errors), errors


@pytest.mark.parametrize("path", ["//host.invalid/share/x", "\\\\host.invalid\\share\\x", "\\\\?\\C:\\x", "/etc/x", "\\x", "C:/x",
                                  "c:x", "x\n", "a\x1b[2Jb", "a\x9bb", "a\u2028b"])
def test_a_path_out_of_reach_is_refused_and_never_opened(tmp_path, monkeypatch, path):
    """Opening a network path alone would send the machine's credentials to the host it names."""
    entry = {"file": path, "sha256": "0" * 64}
    opened = []
    f = front(tmp_path, data(frozen=[entry], act=path))
    d = beside(tmp_path, data(sheet=entry))
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda p: opened.append(p) or real(p))
    errors = shiftsheet.check(f).errors
    assert any("shift.frozen[0].file" in e for e in errors) and any("shift.act" in e for e in errors)
    assert any("shift.sheet.file" in e for e in shiftsheet.check(d).errors)
    assert opened == [f, d]


def test_a_folder_is_no_frozen_file(tmp_path):
    (tmp_path / "scripts").mkdir()
    (error,) = shiftsheet.check(front(tmp_path, data(frozen=[{"file": "scripts", "sha256": "0" * 64}]))).errors
    assert error == "frozen scripts: cannot be read: no regular file"


def test_a_fence_never_closed_is_refused(tmp_path):
    """Everything after it is code to a reader of Markdown: a block there would be lost without a word."""
    (error,) = shiftsheet.check(front(tmp_path, data(), SHEET + "\n```sh\n## Block 7\n")).errors
    assert error == "the sheet opens a code fence and never closes it: no heading after it is read"


@pytest.mark.parametrize("sep", ["\x0b", "\x0c", "\x1c", "\x85", "\u2028", "\u2029"])
def test_only_a_markdown_line_ending_ends_a_line(tmp_path, sep):
    """A heading a reader of Markdown does not see is none, and a fence such a character seems to close stays open."""
    assert shiftsheet.headings(f"text{sep}## Block 7\n") == []
    assert shiftsheet.headings(f"```\nx{sep}```\n## Block 7\n```\n") == []
    assert shiftsheet.headings("## a\r## b\r\n## c") == ["a", "b", "c"]


def test_what_is_printed_moves_no_terminal(tmp_path, capsys):
    f = tmp_path / "s.md"
    f.write_bytes(b'---\n"\\e[2Jx": 1\n"\\e[2Jx": 2\n---\n')
    assert cli.main(["shift", "check", str(f)]) == 1
    out = capsys.readouterr().out
    assert "\x1b" not in out and "refused" in out


@pytest.mark.parametrize("key", schema.load("shift")["required"])
def test_a_key_left_out_is_refused(tmp_path, key):
    d = data()
    del d[key]
    assert f"shift: missing {key!r}" in shiftsheet.check(front(tmp_path, d)).errors


@pytest.mark.parametrize("repo", [REPO, {**REPO, "branch": None, "head": None}])
def test_what_a_freeze_stands_on_is_accepted(tmp_path, repo):
    """The act is only named: whether it is there and holds the hashes is the freeze's verdict, not this check's."""
    assert shiftsheet.check(front(tmp_path, data(act="freeze.md", repo=repo))).errors == []


@pytest.mark.parametrize("key", list(REPO))
def test_a_key_of_the_repo_left_out_is_refused(tmp_path, key):
    repo = {k: v for k, v in REPO.items() if k != key}
    assert f"shift.repo: missing {key!r}" in shiftsheet.check(front(tmp_path, data(repo=repo))).errors


def test_a_duration_left_out_is_refused(tmp_path):
    """null says « not known »; no key at all says nothing."""
    d = data(steps=[{"id": "block-0", "stop": True}, *STEPS[1:]])
    assert "shift.steps[0]: missing 'min'" in shiftsheet.check(front(tmp_path, d)).errors


def test_forbidden_hours_need_their_timezone(tmp_path):
    d = data()
    del d["tz"]
    assert shiftsheet.check(front(tmp_path, d)).errors == ["forbidden: its hours need tz, their timezone"]


def test_a_frozen_sheet_that_changed_is_refused_and_its_headings_not_judged(tmp_path):
    f = beside(tmp_path, data())
    (tmp_path / "frozen.md").write_bytes(b"## Block 7\n")
    (error,) = shiftsheet.check(f).errors
    assert error.startswith("sheet frozen.md: its SHA-256 is ")


def test_a_frozen_script_that_changed_is_refused(tmp_path):
    (tmp_path / "move.sh").write_bytes(b"echo other\n")
    (error,) = shiftsheet.check(front(tmp_path, data(frozen=[{"file": "move.sh", "sha256": sha("echo move\n")}]))).errors
    assert error.startswith("frozen move.sh: its SHA-256 is ")


def test_a_data_file_names_its_sheet(tmp_path):
    f = tmp_path / "data.yaml"
    f.write_text(yaml.safe_dump(data()), encoding="utf-8")
    assert shiftsheet.check(f).errors == ["sheet: missing: a data file names its sheet and the sheet's SHA-256"]


@pytest.mark.parametrize("raw, said", [
    (b"# a sheet\n", "no front matter"), (b"---\nv: 1\n", "no front matter"), (b"---\n[1]\n---\n", "not a mapping"),
    (b"---\n---\n", "not a mapping"), (b"---\nv: [\n---\n", "not YAML"),
    (b"---\nv: 1\nv: 1\n---\n", "the key v is written twice"), (b"---\nd: 2026-02-30\n---\n", "not YAML"),
    (b"\xff\xfe", "not UTF-8"), (b"", "no front matter")])
def test_a_file_that_is_no_sheet_is_refused_not_a_crash(tmp_path, raw, said):
    f = tmp_path / "s.md"
    f.write_bytes(raw)
    (error,) = shiftsheet.check(f).errors
    assert said in error


def test_an_unknown_key_is_noted_in_read_mode_and_refused_in_strict(tmp_path):
    f = front(tmp_path, data(weather="dry"))
    rep = shiftsheet.check(f, schema.READ)
    assert rep.errors == [] and rep.notes == ["shift: unknown field 'weather'"]
    assert shiftsheet.check(f, schema.STRICT).errors == ["shift: unexpected field 'weather'"]


# --- the pieces ---

def test_headings_skip_the_code_fences():
    text = "# a #\n~~~\n# b\n```\n# c\n~~~\n## d\n````x\n```\n# e\n````\n   ### f\n    # g\n#h\n"
    assert shiftsheet.headings(text) == ["a", "d", "f"]


@pytest.mark.parametrize("heading, want", [
    ("Block 2", "block-2"), ("block 2 : read", "block-2"), ("Block 2 — read", "block-2"), ("Block A0bis: x", "block-a0bis"),
    ("Block back-1", "block-back-1"), ("Block 0 (day A)", "block-0"), ("Blocks to know", ""), ("Block", ""),
    ("The block 2", "")])
def test_block_id(heading, want):
    assert shiftsheet.block_id(heading, "Block") == want


# --- the format's fixtures and the command ---

def test_the_fixtures_match_the_schema():
    older, newer = (yaml.safe_load((FIXTURES / f"{w}.yaml").read_text(encoding="utf-8")) for w in ("older", "newer"))
    assert schema.validate("shift", older) == ([], [])
    errors, unknown = schema.validate("shift", newer, schema.READ)
    assert errors == [] and len(unknown) == 2
    assert set(newer) - {"weather"} == set(schema.load("shift")["properties"])   # every key is shown once


def test_the_command(tmp_path, capsys):
    good = front(tmp_path, data())
    assert cli.main(["shift", "check", str(good)]) == 0
    out = capsys.readouterr().out
    assert "the sheet and its data agree (lab-db-move, 3 step(s), duration not known: block-0)" in out
    bad = tmp_path / "bad.md"
    bad.write_text("no data\n", encoding="utf-8")
    assert cli.main(["shift", "check", str(good), str(bad)]) == 1
    assert f"{bad}: refused\n  - no front matter" in capsys.readouterr().out
    assert cli.main(["shift", "check", "--json", str(bad)]) == 1
    (row,) = json.loads(capsys.readouterr().out)
    assert list(row) == ["file", "id", "steps", "unknown_min", "errors", "notes"] and row["errors"]
    assert cli.main(["shift"]) == 2
