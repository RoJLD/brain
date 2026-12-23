"""installer/start.sh: the first start on a bare machine (packages/brain/docs/launch.md, « The first start »).

Run under a POSIX sh in a copy of the engine's layout, beside a preflight whose output the test chooses, with stubs for
gh, sudo and curl that log their calls and a real git whose clone source is a local repo (url.<dir>.insteadOf).
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "installer" / "start.sh"
SH = shutil.which("dash") or shutil.which("sh")
pytestmark = pytest.mark.skipif(os.name != "posix" or SH is None, reason="a POSIX sh (Linux CI)")

ROOT = "== 1. As root, once: one line for all ==\nsudo sh -c 'apt-get install -y cron'\n\n"
HOME = ("== 2. In your home, no sudo: gh 1.2.3 (each archive checked) ==\n"
        "mkdir -p \"$HOME/.local\" && \\\n  echo done > \"$HOME/.local/installed\"\n\n")
END = "== The owner's gestures, in order ==\n\n3. [todo] the installer\n"


class Bare:
    def __init__(self, tmp: Path):
        self.tmp, self.home, self.bin = tmp, tmp / "home", tmp / "bin"
        self.engine, self.log = tmp / "engine", tmp / "calls.log"
        self.installer = self.engine / "packages" / "brain" / "installer"
        for d in (self.home, self.bin, self.installer):
            d.mkdir(parents=True)
        shutil.copy(SCRIPT, self.installer / "start.sh")
        for util in ("sh", "sed", "cat", "mkdir", "git"):
            (self.bin / util).symlink_to(shutil.which(util))
        self.env = {"HOME": str(self.home), "PATH": str(self.bin), "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.com",
                    "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.com"}
        self.preflight(HOME + END, 1)
        self.stub("sudo")
        self.stub("curl")
        # logged in only once `gh auth login` ran
        self.stub("gh", f'case "$*" in "auth status"*) [ -e "{tmp}/in" ] ;; "auth login"*) : > "{tmp}/in" ;; esac')
        source = tmp / "github" / "ada" / "my-brain.git"
        self.repo(source, "config.json")
        self.git("config", "--global", f"url.{tmp}/github/.insteadOf", "https://github.com/")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], env=self.env, check=True, capture_output=True)

    def repo(self, path: Path, *files: str) -> None:
        path.mkdir(parents=True, exist_ok=True)
        for name in files:
            (path / name).write_text("{}\n", encoding="utf-8")
        self.git("init", "-q", str(path))
        self.git("-C", str(path), "add", "-A")
        self.git("-C", str(path), "commit", "-q", "-m", "first")

    def preflight(self, out: str, code: int) -> None:
        (self.installer / "preflight.sh").write_text(
            f'echo "preflight $*" >> "{self.log}"\ncat <<\'EOT\'\n{out}EOT\nexit {code}\n', encoding="utf-8")

    def stub(self, name: str, body: str = "exit 0") -> None:
        path = self.bin / name
        path.write_text(f'#!{SH}\necho "{name} $*" >> "{self.log}"\n{body}\n', encoding="utf-8")
        path.chmod(0o755)

    def run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([SH, str(self.installer / "start.sh"), *args], env=self.env, capture_output=True,
                              text=True, timeout=60, cwd=self.tmp)

    def calls(self, name: str) -> list[str]:
        lines = self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []
        return [x for x in lines if x.startswith(name + " ")]


@pytest.fixture
def bare(tmp_path):
    return Bare(tmp_path)


def test_the_plan_changes_nothing_and_starts_no_gh(bare):
    bare.preflight(ROOT + HOME + END, 1)
    before = sorted(bare.home.rglob("*"))
    r = bare.run("--repo", "ada/my-brain")
    assert r.returncode == 0, r.stderr
    assert "apt-get install -y cron" in r.stdout and ".local/installed" in r.stdout
    assert f"ada/my-brain into {bare.home}/my-brain" in r.stdout
    assert sorted(bare.home.rglob("*")) == before
    assert not bare.calls("gh") and not bare.calls("sudo")


def test_apply_installs_logs_in_clones_then_checks_again(bare):
    r = bare.run("--repo", "ada/my-brain", "--machine", "box1", "--apply")
    assert r.returncode == 1, r.stderr   # the preflight's own code: something is still missing
    assert (bare.home / ".local" / "installed").exists()
    assert (bare.home / "my-brain" / "config.json").exists()
    assert [c.split(" --")[0] for c in bare.calls("gh")] == ["gh auth status", "gh auth login", "gh auth setup-git"]
    assert bare.calls("preflight") == [f"preflight --personal {bare.home}/my-brain --machine box1"] * 2
    assert r.stdout.rstrip().endswith("the installer")
    assert not bare.calls("sudo")


def test_a_second_apply_logs_in_and_clones_nothing(bare):
    bare.run("--repo", "ada/my-brain", "--apply")
    (bare.home / "my-brain" / "mine.txt").write_text("kept", encoding="utf-8")
    bare.preflight(END, 0)
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert r.returncode == 0, r.stderr
    assert len([c for c in bare.calls("gh") if "auth login" in c]) == 1
    assert (bare.home / "my-brain" / "mine.txt").read_text(encoding="utf-8") == "kept"


def test_a_failed_home_install_stops_before_the_login(bare):
    bare.preflight(HOME.replace("mkdir -p", "false") + END, 1)
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert r.returncode == 1 and "a home install failed" in r.stderr
    assert not bare.calls("gh")


def test_a_refused_login_stops_before_the_clone(bare):
    bare.stub("gh", "exit 1")
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert r.returncode == 1 and "login did not end" in r.stderr
    assert not (bare.home / "my-brain").exists()


def test_no_downloader_names_the_root_line(bare):
    (bare.bin / "curl").unlink()
    bare.preflight(ROOT + HOME + END, 1)
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert r.returncode == 1 and "apt-get install -y cron" in r.stderr
    assert not (bare.home / ".local" / "installed").exists()


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="ssh-keygen signs the tag")
@pytest.mark.parametrize("known", [True, False])
def test_the_engines_tag_is_verified_against_the_brains_keys(bare, known):
    (bare.bin / "ssh-keygen").symlink_to(shutil.which("ssh-keygen"))
    keys = {}
    for name in ("release", "other"):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(bare.tmp / name)], check=True)
        keys[name] = (bare.tmp / f"{name}.pub").read_text(encoding="utf-8")
    source = bare.tmp / "github" / "ada" / "my-brain.git"
    (source / "allowed_signers").write_text("ada " + keys["release" if known else "other"], encoding="utf-8")
    bare.repo(source, "config.json")
    bare.repo(bare.engine)
    bare.git("-C", str(bare.engine), "-c", "gpg.format=ssh", "-c", f"user.signingkey={bare.tmp / 'release'}",
             "tag", "-s", "v9.9.9", "-m", "v9.9.9")
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert r.returncode == 1
    assert ("v9.9.9 is signed by" in r.stdout) is known
    assert ("NOT verified" in r.stderr) is not known
    assert len(bare.calls("preflight")) == (2 if known else 1)


@pytest.mark.parametrize("args", [(), ("--repo",), ("--repo", "my-brain"), ("--repo", "a/b/c"), ("--repo", "a/$(b)"),
                                  ("--repo", "--upload-pack=x/y"), ("--repo", "a/b", "--machine", "a b"), ("--no",)])
def test_a_usage_error_exits_2(bare, args):
    r = bare.run(*args)
    assert r.returncode == 2 and "usage: sh start.sh" in r.stderr
    assert not bare.calls("preflight")
