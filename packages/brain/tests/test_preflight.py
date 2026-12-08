"""installer/preflight.sh: stage 0 of a launch (wi-brain-launch-preflight; packages/brain/docs/launch.md).

A POSIX script that needs only a shell: it lists what the machine lacks with the command for each (one root line, the
user-home installs), prints the owner's gestures in order, and changes nothing. The machine is a folder of stubs: the
PATH holds only them and the few utilities the script reads with (sed, grep, cat), so a tool is missing by being left
out. Each stub writes its call to a log: the script runs no sudo, no download, no package manager, no write.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1]
SCRIPT = PACKAGE / "installer" / "preflight.sh"
TEXT = SCRIPT.read_text(encoding="utf-8")

SH = shutil.which("dash") or shutil.which("sh")
POSIX = os.name == "posix" and SH is not None
needs_posix = pytest.mark.skipif(not POSIX, reason="runs the script under a POSIX sh with a PATH of stubs (Linux CI)")

UBUNTU = 'PRETTY_NAME="Ubuntu 24.04 LTS"\nID=ubuntu\nID_LIKE=debian\nVERSION_ID="24.04"\n'
FEDORA = 'NAME="Fedora Linux"\nID=fedora\nVERSION_ID=41\n'
ALPINE = "NAME=\"Alpine Linux\"\nID=alpine\nVERSION_ID=3.20.3\n"

# tools that change a machine: never run by the script, whatever it prints
WRITERS = ("sudo", "su", "curl", "wget", "apt-get", "dnf", "yum", "zypper", "apk", "pacman", "brew", "tar", "mkdir",
           "ln", "chmod", "sha256sum", "useradd", "rm", "mv", "cp", "tee", "touch")


class Machine:
    """A bare Linux machine: a root (os-release), a home, and a PATH of stubs."""

    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        self.root = tmp_path / "root"
        self.home = tmp_path / "home" / "u"
        self.bin = tmp_path / "bin"
        self.log = tmp_path / "calls.log"
        for d in (self.root / "etc", self.home, self.bin):
            d.mkdir(parents=True)
        self.os_release(UBUNTU)
        for util in ("sed", "grep", "cat"):
            (self.bin / util).symlink_to(shutil.which(util))
        self.env = {"HOME": str(self.home), "PATH": str(self.bin), "BRAIN_PREFLIGHT_ROOT": str(self.root),
                    "LC_ALL": "C"}
        self.stub("id", 'case "$1" in -un) echo u ;; -u) echo 1000 ;; esac', log=False)
        self.uname()
        self.stub("bash")

    def os_release(self, text: str) -> None:
        (self.root / "etc" / "os-release").write_text(text, encoding="utf-8")

    def uname(self, kernel="Linux", arch="x86_64", host="host-1") -> None:
        self.stub("uname", f'case "$1" in -s) echo {kernel} ;; -m) echo {arch} ;; -n) echo {host} ;; esac', log=False)

    def stub(self, name: str, body: str = "exit 0", log: bool = True, where: Path | None = None) -> Path:
        path = (where or self.bin) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        record = f'printf "%s %s\\n" {name} "$*" >> "{self.log}"\n' if log else ""
        path.write_text(f"#!{SH}\n{record}{body}\n", encoding="utf-8", newline="\n")
        path.chmod(0o755)
        return path

    def complete(self) -> None:
        """Every tool there, the login, the identity, the lingering and the topic done."""
        self.stub("git", 'case "$*" in --version) echo "git version 2.43.0" ;;'
                         ' "config --global user.name") echo "A Name" ;;'
                         ' "config --global user.email") echo "a@example.com" ;; esac')
        self.python("3.12")
        self.stub("pwsh", "echo 7.6.11")
        self.stub("gh", 'case "$1" in --version) echo "gh version 2.106.1 (2026-12-04)" ;; auth) echo tok ;; esac')
        self.stub("curl")
        self.stub("tar")
        self.stub("sha256sum")
        self.stub("apt-get")
        self.stub("sudo")
        self.stub("claude")
        self.stub("brain")
        self.stub("loginctl", "echo Linger=yes")
        (self.home / ".profile").write_text("export BRAIN_NTFY_TOPIC=t\n", encoding="utf-8")
        self.env["BRAIN_MACHINE"] = "host-1"

    def python(self, version: str, ensurepip: bool = True) -> None:
        self.stub("python3", f'case "$2" in *version_info*) echo {version} ;; *ensurepip*) exit {0 if ensurepip else 1} ;; esac')

    def run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([SH, str(SCRIPT), *args], env=self.env, capture_output=True, text=True, timeout=60,
                              cwd=self.tmp)

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []


@pytest.fixture
def machine(tmp_path):
    return Machine(tmp_path)


def section(out: str, title: str) -> str:
    """The lines of a section (== title ... ==) up to the next blank line."""
    m = re.search(rf"^== {re.escape(title)}.*?==\n(.*?)(?:\n\n|\Z)", out, re.S | re.M)
    return m.group(1) if m else ""


# ---------------------------------------------------------------- the file itself (every platform)

def test_the_script_is_posix_sh_with_lf_endings():
    raw = SCRIPT.read_bytes()
    assert raw.startswith(b"#!/bin/sh\n")
    assert b"\r" not in raw
    # the usual bash-isms a dash or a busybox sh refuses
    code = "\n".join(line for line in TEXT.splitlines() if not line.lstrip().startswith("#"))
    for bashism in ("[[ ", "function ", "local ", "${!", "<<<", "$'", "declare ", "source ", "pipefail"):
        assert bashism not in code, bashism


def test_the_pins_are_a_version_and_a_sha256_each():
    pins = dict(re.findall(r"^([a-z_0-9]+)=([0-9a-f.]+)$", TEXT, re.M))
    assert re.fullmatch(r"\d+\.\d+\.\d+", pins["pwsh_version"])
    assert re.fullmatch(r"\d+\.\d+\.\d+", pins["gh_version"])
    sums = {k: v for k, v in pins.items() if "sha256" in k}
    assert len(sums) == 5
    for key, value in sums.items():
        assert re.fullmatch(r"[0-9a-f]{64}", value), key
    assert len(set(sums.values())) == 5


def test_the_script_names_no_root_command_it_would_run():
    """sudo appears only in what it prints: never as a command of the script."""
    for line in TEXT.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or not re.search(r"\bsudo\b", stripped):
            continue
        assert re.search(r"""["'].*\bsudo\b|have sudo|\bsudo:""", stripped), stripped


# ---------------------------------------------------------------- the escaping helper

def _shq(value: str) -> str:
    body = re.search(r"^shq\(\) \{\n.*?^\}\n", TEXT, re.S | re.M).group(0)
    script = body + 'shq "$1"\n'
    return subprocess.run([SH, "-c", script, "shq", value], capture_output=True, text=True, check=True, timeout=30,
                          env={"PATH": os.environ["PATH"]}).stdout


@needs_posix
@pytest.mark.parametrize("value", ["plain/path-1.2_x", "", "with space", "it's", "a'b'c", "$HOME and $(id)",
                                   "100% %s %n", "two\nlines", "trailing newline\n", "&amp; &lt;x&gt; \"q\"",
                                   "back\\slash `tick`", "*?[glob]"])
def test_shq_round_trips_through_a_shell(value):
    quoted = _shq(value)
    back = subprocess.run([SH, "-c", f"printf '%s' {quoted}"], capture_output=True, text=True, check=True,
                          timeout=30).stdout
    assert back == value


@needs_posix
def test_shq_keeps_a_safe_value_bare():
    assert _shq("/srv/work/brain-engine") == "/srv/work/brain-engine"
    assert _shq("v0.9.1") == "v0.9.1"
    assert _shq("a b") == "'a b'"


# ---------------------------------------------------------------- the machine

@needs_posix
def test_a_bare_ubuntu_gets_one_root_line_and_the_home_installs(machine):
    machine.stub("apt-get")
    machine.stub("sudo")
    r = machine.run()
    assert r.returncode == 1, r.stdout + r.stderr
    out = r.stdout
    assert "missing  git" in out and "missing  python3 3.10 or later" in out and "missing  pwsh" in out
    root = section(out, "1. As root")
    assert root.strip() == "sudo sh -c 'apt-get update && apt-get install -y git python3 python3-venv curl tar cron'"
    home = section(out, "2. In your home")
    assert "/powershell-7.6.11-linux-x64.tar.gz" in home and "gh_2.106.1_linux_amd64.tar.gz" in home
    assert home.count("sha256sum -c -") == 2
    assert str(machine.home / ".local" / "bin" / "pwsh") in home
    assert out.rstrip().endswith("then run this again")


@needs_posix
def test_it_changes_nothing(machine):
    for tool in WRITERS:
        machine.stub(tool)
    machine.stub("loginctl", 'case "$1" in show-user) echo Linger=no ;; esac')
    before = sorted(p.relative_to(machine.tmp) for p in machine.tmp.rglob("*"))
    r = machine.run("--personal", str(machine.home / "brain"))
    assert r.returncode == 1
    called = {c.split(" ", 1)[0] for c in machine.calls()}
    assert not called & set(WRITERS), machine.calls()
    assert all(c == "loginctl show-user u --property=Linger" for c in machine.calls() if c.startswith("loginctl"))
    after = sorted(p.relative_to(machine.tmp) for p in machine.tmp.rglob("*") if p != machine.log)
    assert after == before


@needs_posix
def test_a_complete_machine_is_ready_with_the_seat_left(machine):
    machine.complete()
    r = machine.run()
    assert r.returncode == 0, r.stdout + r.stderr
    out = r.stdout
    assert "== 1. As root" not in out and "== 2. In your home" not in out
    assert "1. [done] sudo: nothing needs root here" in out
    assert "2. [done] the GitHub login" in out and "gh auth login" not in out
    assert "3. [done] the installer" in out and "BRAIN_MACHINE is set" in out
    assert "4. [done] git's identity" in out
    assert "5. [todo] the seat" in out and "brain seat set <account> --default --apply" in out
    assert "6. [done] arming the alerts pass" in out
    assert "ready    nothing required is missing" in out
    assert "a@example.com" not in out and "BRAIN_NTFY_TOPIC=t" not in out


@needs_posix
def test_the_gestures_come_in_their_order(machine):
    out = machine.run().stdout
    titles = re.findall(r"^\d+\. \[(?:todo|done)\] (.*?)[:(]", out, re.M)
    assert [t.strip() for t in titles] == ["sudo", "the GitHub login", "the installer", "git's identity", "the seat",
                                          "arming the alerts pass"]


@needs_posix
def test_python_without_ensurepip_asks_for_the_venv_package(machine):
    machine.complete()
    machine.python("3.12", ensurepip=False)
    r = machine.run()
    assert r.returncode == 1
    assert "missing  python3-venv: python3 3.12 cannot make a venv" in r.stdout
    assert section(r.stdout, "1. As root").strip() == "sudo sh -c 'apt-get update && apt-get install -y python3-venv'"


@needs_posix
def test_an_old_python_is_said_and_not_patched_by_a_package(machine):
    machine.complete()
    machine.python("3.8")
    r = machine.run()
    assert r.returncode == 1
    assert "python3 3.10 or later: python3 is 3.8" in r.stdout
    assert "== 1. As root" not in r.stdout


@needs_posix
def test_lingering_off_joins_the_root_line(machine):
    machine.complete()
    machine.stub("loginctl", "echo Linger=no")
    r = machine.run()
    assert r.returncode == 0
    assert section(r.stdout, "1. As root").strip() == "sudo sh -c 'loginctl enable-linger u'"
    assert "1. [todo] sudo: the root line above, once (system packages, then the lingering" in r.stdout
    assert "6. [todo] arming the alerts pass" in r.stdout


@needs_posix
def test_root_runs_the_line_without_sudo_and_su_where_no_sudo(machine):
    machine.stub("apt-get")
    machine.stub("id", 'case "$1" in -un) echo root ;; -u) echo 0 ;; esac', log=False)
    assert section(machine.run().stdout, "1. As root").startswith("sh -c 'apt-get update")
    machine.stub("id", 'case "$1" in -un) echo u ;; -u) echo 1000 ;; esac', log=False)
    assert section(machine.run().stdout, "1. As root").startswith("su -c 'apt-get update")


@needs_posix
def test_no_systemd_falls_back_to_the_crontab(machine):
    machine.complete()
    machine.stub("loginctl", "exit 1")
    machine.stub("crontab")
    r = machine.run()
    assert "ok       crontab (no user systemd here" in r.stdout
    assert "== 1. As root" not in r.stdout


@needs_posix
def test_fedora_names_its_own_packages(machine):
    machine.os_release(FEDORA)
    machine.stub("dnf")
    machine.stub("sudo")
    machine.stub("loginctl", "exit 1")
    root = section(machine.run().stdout, "1. As root").strip()
    assert root == "sudo sh -c 'dnf install -y git python3 curl tar cronie'"


@needs_posix
def test_arm64_and_musl_take_their_own_archives(machine):
    machine.uname(arch="aarch64")
    home = section(machine.run().stdout, "2. In your home")
    assert "powershell-7.6.11-linux-arm64.tar.gz" in home and "gh_2.106.1_linux_arm64.tar.gz" in home
    assert re.search(r"92e565d5\w+ .*arm64", home)
    machine.uname(arch="x86_64")
    machine.os_release(ALPINE)
    home = section(machine.run().stdout, "2. In your home")
    assert "powershell-7.6.11-linux-musl-x64.tar.gz" in home and "7327250d" in home


@needs_posix
def test_an_architecture_without_archives_points_at_the_package_manager(machine):
    machine.uname(arch="riscv64")
    out = machine.run().stdout
    assert "== 2. In your home" not in out
    assert "no user-home archive for Linux riscv64" in out


@needs_posix
def test_claude_found_only_in_the_apps_remote_folder_is_passed_to_the_installer(machine):
    machine.complete()
    (machine.bin / "claude").unlink()
    cli = machine.stub("claude", where=machine.home / ".claude" / "remote" / "ccd-cli" / "2.1.0")
    r = machine.run()
    assert f"ok       claude {cli}" in r.stdout
    assert f"install.ps1 -Claude {cli}" in r.stdout


@needs_posix
def test_the_installer_lines_quote_a_personal_folder_and_verify_the_tag(machine):
    weird = str(machine.home / "my brain's $x")
    out = machine.run("--personal", weird, "--tag", "v1.2.3", "--engine-dir", str(machine.home / "engine")).stdout
    plan = next(line for line in out.splitlines() if line.rstrip().endswith("# the plan: read it"))
    personal = plan.split(" -Personal ", 1)[1].split("  ")[0].strip()
    back = subprocess.run([SH, "-c", f"printf '%s' {personal}"], capture_output=True, text=True, timeout=30).stdout
    assert back == weird
    assert "verify-tag v1.2.3" in out and "gpg.ssh.allowedSignersFile=" in out
    assert "git clone --branch v1.2.3 https://github.com/RoJLD/brain.git" in out
    assert "gh repo clone <owner>/<your brain>" in out


@needs_posix
def test_run_from_its_checkout_it_names_that_checkout_and_its_version(machine):
    out = machine.run().stdout
    init = (PACKAGE / "src" / "brain" / "__init__.py").read_text(encoding="utf-8")
    version = re.search(r'__version__ = "([^"]+)"', init).group(1)
    assert out.startswith(f"brain preflight v{version}:")
    assert f"pwsh -NoProfile -File {PACKAGE / 'installer' / 'install.ps1'}" in out
    assert "git clone" not in out


@needs_posix
def test_a_copy_alone_says_vx_y_z_and_the_default_engine_folder(machine):
    alone = machine.tmp / "preflight.sh"
    shutil.copy(SCRIPT, alone)
    r = subprocess.run([SH, str(alone)], env=machine.env, capture_output=True, text=True, timeout=60)
    assert r.stdout.startswith("brain preflight vX.Y.Z:")
    assert f"git clone --branch vX.Y.Z https://github.com/RoJLD/brain.git {machine.home / 'brain-engine'}" in r.stdout


@needs_posix
def test_the_machine_name_is_the_host_or_the_flag(machine):
    assert "'export BRAIN_MACHINE=host-1'" in machine.run().stdout
    assert "'export BRAIN_MACHINE=svc-9'" in machine.run("--machine", "svc-9").stdout
    machine.uname(host="bad host")
    assert "'export BRAIN_MACHINE=<name>'" in machine.run().stdout


@needs_posix
@pytest.mark.parametrize("args, code", [(["--help"], 0), (["-h"], 0), (["--nope"], 2), (["--tag"], 2),
                                        (["--machine", "a b"], 2), (["--machine", "x;rm"], 2)])
def test_usage_and_exit_codes(machine, args, code):
    r = machine.run(*args)
    assert r.returncode == code
    if code == 0:
        assert r.stdout.startswith("usage: sh preflight.sh")
    else:
        assert "usage:" in r.stderr or "--machine takes" in r.stderr


@needs_posix
def test_wget_alone_downloads_with_wget(machine):
    machine.stub("wget")
    home = section(machine.run().stdout, "2. In your home")
    assert "wget -qO " in home and "curl" not in home
