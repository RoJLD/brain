import json

import pytest

from brain import boundary, cli, config

from conftest import run_git


MANIFEST = """v: 1
rules:
  - {glob: "notes/**/_generated_*.yaml", side: generated}
  - {glob: "src/brain/**", side: engine, target: "packages/brain/src/brain/"}
  - {glob: "install.ps1", side: engine, target: "packages/brain/installer/install.ps1"}
  - {glob: ".claude-plugin/*.json", side: claude}
  - {glob: "notes/**", side: personal}
  - {glob: "LICENSE", side: personal}
  - {glob: "boundary.yaml", side: personal}
  - {glob: "config.json", side: personal, init: "brain init"}
  - {glob: "old/**", side: personal}
"""


@pytest.fixture
def repo(git_repo, monkeypatch):
    """git_repo plus engine, personal, claude and generated files, a config.json with denied terms, boundary.yaml."""
    files = {"src/brain/cli.py": "# Ada's command, run from E:\\Work\\box1\n", "src/brain/sub/x.py": "ada = 1\n",
             "install.ps1": "Write-Host 'for Ada on BOX1'\n", ".claude-plugin/marketplace.json": "{}\n",
             "notes/graph/nodes/_generated_x.yaml": "[]\n", "LICENSE": "Copyright Ada\n",
             "src/brain/data.bin": b"\xff\xfe\x00Ada"}
    for rel, text in files.items():
        p = git_repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text) if isinstance(text, bytes) else p.write_text(text, encoding="utf-8")
    (git_repo / boundary.FILE).write_text(MANIFEST, encoding="utf-8")
    (git_repo / config.FILE).write_text(json.dumps(
        {"v": 1, "identity": {"owner": "Ada"},
         "public": {"repos": ["someone/brain"], "deny": {"people": ["Ada"], "hosts": ["box1"], "paths": ["E:/Work"]},
                    "allow": {"LICENSE": "the licence keeps its author's name"}}}), encoding="utf-8")
    run_git(git_repo, "add", "-A")
    run_git(git_repo, "commit", "-q", "-m", "files")
    monkeypatch.setenv("BRAIN_CONFIG", str(git_repo / config.FILE))
    monkeypatch.delenv("BRAIN_PROJECTS", raising=False)
    return git_repo


def test_glob_regex():
    rx = boundary.glob_regex
    assert rx("notes/**").match("notes/a/b.md") and rx("notes/**").match("notes/x")
    assert rx("**/_generated_*.yaml").match("_generated_a.yaml") and rx("**/_generated_*.yaml").match("a/b/_generated_x.yaml")
    assert rx("a/*.py").match("a/x.py") and not rx("a/*.py").match("a/b/x.py")
    assert rx("README.md").match("README.md") and not rx("README.md").match("docs/README.md")
    assert rx("a?.md").match("ab.md") and not rx("a?.md").match("a/.md")


def test_targets():
    r = boundary.Rule("plugins/x/brain/**", "engine", "packages/brain/src/brain/")
    assert r.target_of("plugins/x/brain/schemas/a.json") == "packages/brain/src/brain/schemas/a.json"
    assert boundary.Rule("install.ps1", "engine", "installer/install.ps1").target_of("install.ps1") == \
        "installer/install.ps1"
    assert boundary.Rule("hooks/*.sh", "engine", "adapters/").target_of("hooks/a.sh") == "adapters/a.sh"


def test_classify_first_rule_wins_and_finds_what_is_wrong():
    rules = [boundary.Rule(g, s, t, regex=boundary.glob_regex(g)) for g, s, t in (
        ("notes/**/_generated_*", "generated", ""), ("notes/**", "personal", ""), ("a/**", "engine", "x/"),
        ("b/one.py", "engine", "x/one.py"), ("c/**", "engine", ""), ("gone/**", "personal", ""))]
    c = boundary.classify(rules, ["notes/g/_generated_a.yaml", "notes/j.md", "a/one.py", "b/one.py", "c/z", "top.md"])
    assert c["by_side"]["generated"] == ["notes/g/_generated_a.yaml"] and c["by_side"]["personal"] == ["notes/j.md"]
    assert c["unclassified"] == ["top.md"] and c["stale"] == ["gone/**"]
    assert "boundary.yaml: engine rule 'c/**' has no target" in c["errors"]
    assert any("both leave for x/one.py" in e for e in c["errors"])


def test_init_names_the_wizard_step_of_a_personal_or_claude_file():
    rules = [boundary.Rule("a/**", "engine", "x/", init="brain init", regex=boundary.glob_regex("a/**")),
             boundary.Rule("v.md", "generated", init="brain init", regex=boundary.glob_regex("v.md")),
             boundary.Rule("c.json", "personal", init="brain init", regex=boundary.glob_regex("c.json")),
             boundary.Rule("m.json", "claude", init="brain render", regex=boundary.glob_regex("m.json"))]
    errors = boundary.classify(rules, ["a/x", "v.md", "c.json", "m.json"])["errors"]
    assert errors == ["boundary.yaml: engine rule 'a/**' has an init: only personal and claude files start a new "
                      "user's brain",
                      "boundary.yaml: generated rule 'v.md' has an init: only personal and claude files start a new "
                      "user's brain"]


def test_manifest_errors(tmp_path):
    with pytest.raises(boundary.BoundaryError, match="no boundary.yaml"):
        boundary.load(tmp_path)
    for text, msg in (("v: 1\n", "rules is a list"), ("rules: [{side: engine}]\n", "a mapping with a glob"),
                      ("rules: [{glob: a, side: public}]\n", "side is one of"),
                      ("rules: [{glob: a, side: personal, owner: x}]\n", "unknown key"),
                      ("rules: [{glob: a, side: personal, init: ''}]\n", "init names the wizard step")):
        (tmp_path / boundary.FILE).write_text(text, encoding="utf-8")
        with pytest.raises(boundary.BoundaryError, match=msg):
            boundary.load(tmp_path)


def test_report_and_readiness(repo):
    data = boundary.report(repo)
    assert data["counts"] == {"engine": 4, "personal": 5, "claude": 1, "generated": 1}
    assert data["engine_targets"]["src/brain/sub/x.py"] == "packages/brain/src/brain/sub/x.py"
    assert data["engine_repo"] == "someone/brain" and data["deny_terms"] == 3
    assert data["unclassified"] == [] and data["errors"] == []
    r = data["readiness"]
    # whole words, case-insensitive, \ and / alike; the binary file is unread, LICENSE is personal anyway
    assert r["files"]["src/brain/cli.py"] == {"Ada": 1, "box1": 1, "E:/Work": 1}
    assert r["files"]["src/brain/sub/x.py"] == {"Ada": 1} and r["files"]["install.ps1"] == {"Ada": 1, "box1": 1}
    assert r["total"] == 6 and r["terms"]["people"] == {"Ada": 3} and r["unread"] == ["src/brain/data.bin"]
    assert data["stale"] == ["old/**"]


def test_allow_skips_a_file(repo):
    cfg = config.load(repo)
    r = boundary.readiness(repo, cfg, ["LICENSE", "install.ps1"])
    assert r["allowed"] == ["LICENSE"] and list(r["files"]) == ["install.ps1"]


def test_readiness_max_is_a_ratchet(repo, capsys):
    """boundary.yaml's readiness_max: --check fails once the engine side holds more denied terms."""
    text = (repo / boundary.FILE).read_text(encoding="utf-8")
    (repo / boundary.FILE).write_text(text.replace("v: 1\n", "v: 1\nreadiness_max: 6\n"), encoding="utf-8")
    assert cli.main(["--root", str(repo), "boundary", "--check"]) == 0
    assert "(readiness_max 6)" in capsys.readouterr().out
    (repo / boundary.FILE).write_text(text.replace("v: 1\n", "v: 1\nreadiness_max: 5\n"), encoding="utf-8")
    assert boundary.over(boundary.report(repo)) == 1
    assert cli.main(["--root", str(repo), "boundary", "--check"]) == 1
    assert "error: the engine side holds 6 denied term(s), 1 over readiness_max 5" in capsys.readouterr().out
    assert cli.main(["--root", str(repo), "boundary"]) == 0  # a report, not a check
    capsys.readouterr()
    (repo / boundary.FILE).write_text(text.replace("v: 1\n", "v: 1\nreadiness_max: -1\n"), encoding="utf-8")
    assert cli.main(["--root", str(repo), "boundary"]) == 2


def test_cli_boundary(repo, capsys):
    (repo / "loose.txt").write_text("x\n", encoding="utf-8")
    run_git(repo, "add", "loose.txt")
    assert cli.main(["--root", str(repo), "boundary"]) == 0
    out = capsys.readouterr().out
    assert "leave for the engine's repo (someone/brain)" in out
    assert "readiness: 6 denied term(s) in 3 engine file(s): Ada 3, box1 2, E:/Work 1" in out
    assert "error: loose.txt: no rule of boundary.yaml classifies it" in out
    assert "warning: rule 'old/**' classifies no tracked file" in out
    assert cli.main(["--root", str(repo), "boundary", "--check"]) == 1
    capsys.readouterr()
    assert cli.main(["--root", str(repo), "boundary", "--side", "engine"]) == 0
    assert "install.ps1 -> packages/brain/installer/install.ps1" in capsys.readouterr().out
    assert cli.main(["--root", str(repo), "boundary", "--side", "personal"]) == 0
    personal = capsys.readouterr().out
    assert "config.json  (init: brain init)" in personal and "LICENSE\n" in personal
    assert cli.main(["--root", str(repo), "boundary"]) == 0
    assert "stay here (1 with an init: the setup wizard writes their first version)" in capsys.readouterr().out
    assert cli.main(["--root", str(repo), "boundary", "--readiness"]) == 0
    assert "  src/brain/cli.py: " in capsys.readouterr().out
    assert cli.main(["--root", str(repo), "boundary", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["unclassified"] == ["loose.txt"]
    (repo / boundary.FILE).write_text("v: 1\n", encoding="utf-8")
    assert cli.main(["--root", str(repo), "boundary"]) == 2


# --- what a commit records (--staged, wi-brain-staged-boundary-check) ---

def test_staged_a_new_unclassified_file_is_refused(repo, capsys):
    """A new file no rule classifies fails at the commit, not after it (brain check reads it once committed)."""
    (repo / "web").mkdir()
    (repo / "web" / "app.ts").write_text("export const x = 1\n", encoding="utf-8")
    assert cli.main(["--root", str(repo), "boundary", "--staged"]) == 0   # untracked: not in the commit
    capsys.readouterr()
    run_git(repo, "add", "web/app.ts")
    assert cli.main(["--root", str(repo), "boundary", "--staged"]) == 1
    out = capsys.readouterr().out
    assert "boundary.yaml, staged: 1 file(s) the commit records (unclassified 1)" in out
    assert "error: web/app.ts: no rule of boundary.yaml classifies it" in out and "refused: 1 error(s)" in out


def test_staged_a_personal_name_on_the_engine_side_is_refused(repo, capsys):
    """A new engine file holding the owner's name is refused; the same content classified personal passes."""
    (repo / "src" / "brain" / "new.py").write_text("# Ada's helper on box1\n", encoding="utf-8")
    run_git(repo, "add", "src/brain/new.py")
    data = boundary.staged_report(repo)
    assert data["denied"] == {"src/brain/new.py": {"Ada": [1, 0], "box1": [1, 0]}}
    assert cli.main(["--root", str(repo), "boundary", "--staged"]) == 1
    assert "error: src/brain/new.py: the engine side gains 'Ada' (1, 0 at HEAD), 'box1' (1, 0 at HEAD)" in \
        capsys.readouterr().out
    run_git(repo, "rm", "-q", "--cached", "src/brain/new.py")
    (repo / "notes" / "ada.md").write_text("Ada's notes on box1\n", encoding="utf-8")
    run_git(repo, "add", "notes/ada.md")
    assert cli.main(["--root", str(repo), "boundary", "--staged"]) == 0
    assert "staged: 1 file(s) the commit records (personal 1)" in capsys.readouterr().out


def test_staged_reads_the_index_not_the_working_tree(repo):
    (repo / "src" / "brain" / "new.py").write_text("# Ada\n", encoding="utf-8")
    run_git(repo, "add", "src/brain/new.py")
    (repo / "src" / "brain" / "new.py").write_text("# clean\n", encoding="utf-8")   # not staged: the commit has Ada
    assert boundary.staged_errors(boundary.staged_report(repo))
    run_git(repo, "add", "src/brain/new.py")
    assert not boundary.staged_errors(boundary.staged_report(repo))


def test_staged_a_clean_stage_passes_and_a_held_term_is_no_rise(repo, capsys):
    """A change that adds no denied term passes, even in a file that already held some (the ratchet's business)."""
    (repo / "src" / "brain" / "cli.py").write_text("# Ada's command, run from E:\\Work\\box1\nx = 2\n",
                                                   encoding="utf-8")
    (repo / "src" / "brain" / "clean.py").write_text("y = 1\n", encoding="utf-8")
    run_git(repo, "add", "-A")
    assert cli.main(["--root", str(repo), "boundary", "--staged"]) == 0
    out = capsys.readouterr().out
    assert "staged: 2 file(s) the commit records (engine 2)" in out and out.rstrip().endswith("green")
    run_git(repo, "commit", "-q", "-m", "x")
    assert cli.main(["--root", str(repo), "boundary", "--staged"]) == 0   # nothing staged
    assert "staged: 0 file(s) the commit records\ngreen" in capsys.readouterr().out


def test_staged_a_renamed_file_takes_its_new_side(repo, capsys):
    """A rename is classified by its new path; its denied terms count against its old path's at HEAD."""
    run_git(repo, "mv", "src/brain/sub/x.py", "src/brain/sub/y.py")   # engine to engine, ada = 1 both: no rise
    data = boundary.staged_report(repo)
    assert data["renamed"] == {"src/brain/sub/y.py": "src/brain/sub/x.py"} and not boundary.staged_errors(data)
    assert cli.main(["--root", str(repo), "boundary", "--staged"]) == 0
    assert "renamed: src/brain/sub/x.py -> src/brain/sub/y.py" in capsys.readouterr().out
    (repo / "misc").mkdir()
    run_git(repo, "mv", "src/brain/sub/y.py", "misc/y.py")
    assert boundary.staged_report(repo)["unclassified"] == ["misc/y.py"]
    run_git(repo, "mv", "misc/y.py", "notes/y.py")   # to the personal side: its terms stay private
    data = boundary.staged_report(repo)
    assert data["by_side"]["personal"] == ["notes/y.py"] and not boundary.staged_errors(data)


def test_staged_a_personal_file_moved_or_reclassified_to_the_engine_side_brings_its_terms(repo):
    """A personal file's terms at HEAD are no allowance: renamed into the engine side, or its rule turned engine in
    the same commit, every term it holds counts."""
    (repo / "notes" / "ada.md").write_text("Ada's notes\n", encoding="utf-8")
    run_git(repo, "add", "notes/ada.md")
    run_git(repo, "commit", "-q", "-m", "notes")
    run_git(repo, "mv", "notes/ada.md", "src/brain/ada.md")
    assert boundary.staged_report(repo)["denied"] == {"src/brain/ada.md": {"Ada": [1, 0]}}
    run_git(repo, "mv", "src/brain/ada.md", "notes/ada.md")
    (repo / "notes" / "ada.md").write_text("Ada's notes, more\n", encoding="utf-8")
    text = (repo / boundary.FILE).read_text(encoding="utf-8")
    (repo / boundary.FILE).write_text(text.replace("rules:\n", 'rules:\n  - {glob: "notes/ada.md", side: engine, '
                                                               'target: "ada.md"}\n'), encoding="utf-8")
    run_git(repo, "add", "-A")
    assert boundary.staged_report(repo)["denied"] == {"notes/ada.md": {"Ada": [1, 0]}}


def test_staged_in_a_repo_with_no_commit_yet(tmp_path, monkeypatch, capsys):
    from conftest import git_init
    repo = git_init(tmp_path / "fresh")
    (repo / boundary.FILE).write_text(MANIFEST, encoding="utf-8")
    (repo / config.FILE).write_text(json.dumps({"v": 1, "public": {"deny": {"people": ["Ada"]}}}),
                                    encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(repo / config.FILE))
    monkeypatch.delenv("BRAIN_PROJECTS", raising=False)
    assert cli.main(["--root", str(repo), "boundary", "--staged"]) == 0   # an empty index: the working tree's rules
    assert "staged: 0 file(s) the commit records, no commit yet" in capsys.readouterr().out
    (repo / "src" / "brain").mkdir(parents=True)
    (repo / "src" / "brain" / "a.py").write_text("ada = 1\n", encoding="utf-8")
    (repo / "top.md").write_text("x\n", encoding="utf-8")
    run_git(repo, "add", "-A")
    data = boundary.staged_report(repo)
    assert not data["head"] and data["unclassified"] == ["top.md"]
    assert data["denied"] == {"src/brain/a.py": {"Ada": [1, 0]}}
    assert cli.main(["--root", str(repo), "boundary", "--staged"]) == 1
    capsys.readouterr()


def test_staged_rules_come_from_the_index(repo):
    """The commit that adds a file and its rule passes; a rule only in the working tree does not count."""
    (repo / "web").mkdir()
    (repo / "web" / "app.ts").write_text("x\n", encoding="utf-8")
    text = (repo / boundary.FILE).read_text(encoding="utf-8") + '  - {glob: "web/**", side: personal}\n'
    (repo / boundary.FILE).write_text(text, encoding="utf-8")
    run_git(repo, "add", "web/app.ts")
    assert boundary.staged_report(repo)["unclassified"] == ["web/app.ts"]
    run_git(repo, "add", boundary.FILE)
    data = boundary.staged_report(repo)
    assert data["unclassified"] == [] and data["errors"] == []
    (repo / boundary.FILE).write_text(text + '  - {glob: "w/**", side: engine}\n', encoding="utf-8")
    run_git(repo, "add", boundary.FILE)   # boundary.yaml staged: its rules' errors count
    assert boundary.staged_report(repo)["errors"] == ["boundary.yaml: engine rule 'w/**' has no target"]


def test_name_status_reads_renames_and_copies():
    raw = b"A\0new.md\0R087\0old.py\0new.py\0C100\0a.py\0b.py\0M\0x y.md\0"
    assert boundary.name_status(raw) == [("new.md", "new.md"), ("new.py", "old.py"), ("b.py", "a.py"),
                                         ("x y.md", "x y.md")]
