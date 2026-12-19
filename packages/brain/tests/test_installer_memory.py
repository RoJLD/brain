"""install.ps1's memory step (wi-brain-installer-foreign-memory-keys): a note is copied only into a project folder this
machine has, by the sync's own rule (brain.memorykeys.local_dir), where it created another machine's folders; and
-ExportMemory exports only the keys the sync would, after the secret scan, and never replaces a note of the brain it
cannot tell is older, where it copied every note of every folder over the brain's.

The installer runs whole, as a plan or with -ExportMemory (never -Apply), on a temporary home; the writing of the import
is its script's (installer/memory_notes.py), run alone."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from brain import memory

PACKAGE = Path(__file__).resolve().parents[1]
INSTALLER = PACKAGE / "installer" / "install.ps1"
SCRIPT = PACKAGE / "installer" / "memory_notes.py"
PS = shutil.which("powershell.exe") or shutil.which("pwsh")
needs_ps = pytest.mark.skipif(not PS, reason="no PowerShell to run install.ps1")
SECRET = "the key is ghp_" + "a1B2" * 9 + "\n"


class World:
    """A personal brain (memory/ of two machines' keys) and this machine's Claude folder, which knows ``here`` alone."""

    def __init__(self, tmp_path: Path):
        self.brain = tmp_path / "my-brain"
        self.claude = tmp_path / "claude"
        self.home = tmp_path / "brain-home"
        (self.claude / "projects" / "here").mkdir(parents=True)
        self.brain.mkdir(parents=True)
        (self.brain / "config.json").write_text(json.dumps({"identity": {"owner": "Ada"}}), encoding="utf-8")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("BRAIN_", "CLAUDE"))}
        self.env.update(BRAIN_HOME=str(self.home), CLAUDE_CONFIG_DIR=str(self.claude), BRAIN_MACHINE="laptop")

    def shared(self, key: str, name: str, text: str = "shared\n") -> Path:
        return self._write(self.brain / "memory" / key / name, text)

    def local(self, key: str, name: str, text: str = "local\n") -> Path:
        return self._write(self.claude / "projects" / key / "memory" / name, text)

    @staticmethod
    def _write(path: Path, text: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        return path

    def base(self, note: str, text: str) -> None:
        """The version this machine last saw equal on both sides, as the sync records it."""
        state = {"v": 1, "notes": {note: {"base": memory.blob_id(text.encode())}}}
        self._write(self.home / "memory-sync" / "state.json", json.dumps(state))

    def install(self, *args: str, personal: str = "") -> subprocess.CompletedProcess:
        return self._run([PS, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(INSTALLER),
                          "-Personal", personal or str(self.brain), "-Python", sys.executable, *args])

    def script(self, *args: str, flags: tuple[str, ...] = ()) -> subprocess.CompletedProcess:
        return self._run([sys.executable, "-I", *flags, "-X", "utf8", str(SCRIPT), *args, "--personal",
                          str(self.brain)])

    def _run(self, argv: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
                              cwd=self.brain, env=self.env)

    def projects(self) -> list[str]:
        return sorted(p.name for p in (self.claude / "projects").iterdir())


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@needs_ps
def test_the_plan_names_no_note_of_a_folder_this_machine_lacks(world):
    world.shared("here", "a.md")
    world.shared("D--other-machine", "b.md")
    r = world.install("-SkipCommand")
    assert r.returncode == 0, r.stdout + r.stderr
    lines = [line for line in r.stdout.splitlines() if line.startswith("memory ")]
    assert any(str(world.claude / "projects" / "here" / "memory" / "a.md") in line for line in lines), r.stdout
    assert str(world.claude / "projects" / "D--other-machine") not in r.stdout
    assert any("D--other-machine" in line and "1 note" in line for line in r.stdout.splitlines()), r.stdout   # said
    assert world.projects() == ["here"] and not (world.claude / "projects" / "here" / "memory").exists()


def test_the_import_writes_only_into_a_project_folder_that_exists(world):
    world.shared("here", "a.md")
    world.shared("here", "mine.md")
    world.shared("here", "a.conflict-desk.md")
    world.shared("D--other-machine", "b.md")
    mine = world.local("here", "mine.md", "my own\n")
    r = world.script("import", "--apply")
    assert r.returncode == 0, r.stdout + r.stderr
    assert world.projects() == ["here"]
    folder = world.claude / "projects" / "here" / "memory"
    assert sorted(p.name for p in folder.iterdir()) == ["a.md", "mine.md"]   # a conflict copy is the reviewer's
    assert (folder / "a.md").read_text(encoding="utf-8") == "shared\n"
    assert mine.read_text(encoding="utf-8") == "my own\n"                     # a local note is never overwritten
    assert "a.md" not in world.script("import", "--apply").stdout             # a second run has nothing to copy


def test_the_import_follows_the_memory_map(world):
    world.shared("D--other-machine", "b.md")
    world.shared("here", "a.md")
    world.env["BRAIN_MEMORY_MAP"] = "here=D--other-machine"
    r = world.script("import", "--apply")
    assert r.returncode == 0, r.stdout + r.stderr
    assert [p.name for p in (world.claude / "projects" / "here" / "memory").iterdir()] == ["b.md"]
    assert world.projects() == ["here"]


def test_the_import_runs_on_a_bare_python_and_the_export_says_what_it_needs(world):
    """A first plan runs before the brain command's venv exists: no dependency of the engine is there (-S: no
    site-packages)."""
    world.shared("here", "a.md")
    world.local("here", "new.md")
    r = world.script("import", flags=("-S",))
    assert r.returncode == 0 and "a.md" in r.stdout, r.stdout + r.stderr
    r = world.script("export", flags=("-S",))
    assert r.returncode == 3 and "Traceback" not in r.stderr and "brain command" in r.stdout, r.stdout + r.stderr
    assert not (world.brain / "memory" / "here" / "new.md").exists()


@needs_ps
def test_a_folder_given_with_a_space_and_a_trailing_separator_is_read(tmp_path):
    world = World(tmp_path / "a space")
    world.shared("here", "a.md")
    r = world.install("-SkipCommand", personal=f"{world.brain}{os.sep}")
    assert r.returncode == 0 and "a.md" in r.stdout, r.stdout + r.stderr


def test_a_folder_that_is_no_brain_is_refused(world):
    (world.brain / "config.json").unlink()
    r = world.script("import")
    assert r.returncode == 2 and "config.json" in r.stderr, r.stdout + r.stderr


def test_the_plan_of_the_import_writes_nothing(world):
    world.shared("here", "a.md")
    r = world.script("import")
    assert r.returncode == 0 and "a.md" in r.stdout
    assert not (world.claude / "projects" / "here" / "memory").exists()


@needs_ps
def test_the_export_holds_a_note_with_a_secret_and_exports_the_others(world):
    world.shared("here", "old.md")
    world.local("here", "new.md")
    world.local("here", "leak.md", SECRET)
    r = world.install("-ExportMemory")
    assert not (world.brain / "memory" / "here" / "leak.md").exists()
    assert (world.brain / "memory" / "here" / "new.md").read_text(encoding="utf-8") == "local\n"
    assert r.returncode == 1, r.stdout + r.stderr                             # a held note is said, and fails the run
    assert "leak.md:1" in r.stdout and "ghp_" not in r.stdout + r.stderr, r.stdout


@needs_ps
def test_the_export_leaves_a_folder_no_project_claims(world):
    world.shared("here", "old.md")
    world.local("here", "new.md")
    world.local("C--somewhere-else", "private.md")
    r = world.install("-ExportMemory")
    assert r.returncode == 0, r.stdout + r.stderr
    assert sorted(p.name for p in (world.brain / "memory").iterdir()) == ["here"]
    assert "C--somewhere-else" in r.stdout


def test_a_folder_an_earlier_export_left_uncommitted_recognizes_no_key(world):
    """The earlier -ExportMemory made memory/<key> for every folder: only a key with committed notes counts."""
    world.shared("here", "old.md")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(world.brain)]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "brain"]):
        subprocess.run([*git, *args], check=True, capture_output=True, timeout=60)
    world.shared("C--somewhere-else", "left.md")
    world.local("C--somewhere-else", "private.md")
    world.local("here", "new.md")
    r = world.script("export")
    assert r.returncode == 0 and "C--somewhere-else" in r.stdout, r.stdout + r.stderr
    assert not (world.brain / "memory" / "C--somewhere-else" / "private.md").exists()
    assert (world.brain / "memory" / "here" / "new.md").is_file()


@needs_ps
def test_the_export_never_replaces_a_note_it_cannot_tell_is_older(world):
    shared = world.shared("here", "a.md", "the brain's\n")
    world.local("here", "a.md", "this machine's\n")
    r = world.install("-ExportMemory")
    assert r.returncode == 0, r.stdout + r.stderr
    assert shared.read_text(encoding="utf-8") == "the brain's\n"
    side = world.brain / "memory" / "here" / "a.conflict-laptop.md"
    assert side.read_text(encoding="utf-8") == "this machine's\n" and "conflict" in r.stdout


def test_the_export_replaces_a_note_only_this_machine_changed_and_keeps_a_newer_one(world):
    edited = world.shared("here", "edited.md", "v1\n")
    world.local("here", "edited.md", "v2\n")
    world.base("here/edited.md", "v1\n")
    assert world.script("export").returncode == 0
    assert edited.read_text(encoding="utf-8") == "v2\n"
    edited.write_text("v3, reviewed\n", encoding="utf-8", newline="\n")       # the brain's moved on; this copy did not
    world.base("here/edited.md", "v2\n")
    assert world.script("export").returncode == 0
    assert edited.read_text(encoding="utf-8") == "v3, reviewed\n"
    assert [p.name for p in edited.parent.iterdir()] == ["edited.md"]
