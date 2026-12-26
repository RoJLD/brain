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
        for util in ("sed", "grep", "cat", "readlink"):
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
        self.icu()
        self.stub("gh")
        hosts = self.home / ".config" / "gh" / "hosts.yml"
        hosts.parent.mkdir(parents=True)
        hosts.write_text("github.com:\n    user: someone\n    git_protocol: https\n", encoding="utf-8")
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
        self.stub("python3", f'case "$*" in *version_info*) echo {version} ;; *ensurepip*) exit {0 if ensurepip else 1} ;; esac')

    def icu(self) -> None:
        lib = self.root / "usr" / "lib" / "x86_64-linux-gnu"
        lib.mkdir(parents=True, exist_ok=True)
        (lib / "libicuuc.so.74").write_text("", encoding="utf-8")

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
    assert root.strip() == "sudo sh -c 'apt-get update && apt-get install -y git python3 python3-venv libicu-dev curl tar cron'"
    home = section(out, "2. In your home")
    assert "/powershell-7.6.11-linux-x64.tar.gz" in home and "gh_2.106.1_linux_amd64.tar.gz" in home
    assert home.count("sha256sum -c -") == 2
    # one line each, to paste from a phone, then this shell's PATH, where pwsh and gh are not yet
    pwsh, gh, path = home.splitlines()
    assert "powershell" in pwsh and "cli/cli" in gh and path == 'export PATH="$HOME/.local/bin:$PATH"'
    assert "\\\n" not in out
    assert str(machine.home / ".local" / "bin" / "pwsh") in home
    assert out.rstrip().endswith("then run this again")


@needs_posix
def test_it_changes_nothing(machine):
    for tool in WRITERS:
        machine.stub(tool)
    machine.stub("pwsh")   # found, and never started: a PowerShell host writes its caches into the home
    machine.stub("gh")     # the same: gh writes a device id at its first run
    machine.stub("loginctl", 'case "$1" in show-user) echo Linger=no ;; esac')
    before = sorted(p.relative_to(machine.tmp) for p in machine.tmp.rglob("*"))
    r = machine.run("--personal", str(machine.home / "brain"))
    assert r.returncode == 1
    called = {c.split(" ", 1)[0] for c in machine.calls()}
    assert not called & {*WRITERS, "pwsh", "gh"}, machine.calls()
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
    assert "5. [todo] the seat" in out and "brain seat set @ACCOUNT --default --apply" in out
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
@pytest.mark.parametrize("system", ["3.8", "", "3.12 without venv"])
@pytest.mark.parametrize("on_path", [True, False])
def test_uvs_python_is_enough_where_the_system_has_none_or_an_old_one(machine, system, on_path):
    """wi-brain-install-uv-python: install.ps1 builds the venv from uv's Python, so the preflight calls it ready."""
    machine.complete()
    if system:
        machine.python(system.split()[0], ensurepip="without" not in system)
    else:
        (machine.bin / "python3").unlink()
    managed = machine.stub("python3.12", 'case "$*" in *version_info*) echo 3.12 ;; esac',
                           where=machine.tmp / "managed")
    # uv's first Python 3 may be the old one: the later request answers; it is told never to download
    machine.stub("uv", '[ "$UV_PYTHON_DOWNLOADS" = never ] || exit 9\n'
                       f'for last; do :; done\n[ "$last" = 3.12 ] && echo "{managed}" || exit 2',
                 where=None if on_path else machine.home / ".local" / "bin")
    r = machine.run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"{managed} 3.12 (venv)" in r.stdout and "\nmissing " not in r.stdout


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
    assert root == "sudo sh -c 'dnf install -y git python3 libicu curl tar cronie'"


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
    plan = next(line for line in out.splitlines() if "install.ps1 -Personal" in line and "-Apply" not in line)
    personal = plan.split(" -Personal ", 1)[1].strip()
    back = subprocess.run([SH, "-c", f"printf '%s' {personal}"], capture_output=True, text=True, timeout=30).stdout
    assert back == weird
    assert "verify-tag --raw refs/tags/v1.2.3" in out and "gpg.ssh.allowedSignersFile=" in out
    engine = machine.home / "engine"   # never clone --branch: git warns that a signed tag « is not a commit »
    assert (f"{{ [ -d {engine}/.git ] || git clone -n https://github.com/RoJLD/brain.git {engine}; }} && "
            f"git -C {engine} checkout -q v1.2.3") in out
    assert "gh repo clone OWNER/REPO" in out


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
    assert f"git clone -n https://github.com/RoJLD/brain.git {machine.home / 'brain-engine'}" in r.stdout


@needs_posix
def test_the_machine_name_is_the_host_or_the_flag(machine):
    assert "'export BRAIN_MACHINE=host-1'" in machine.run().stdout
    assert "'export BRAIN_MACHINE=svc-9'" in machine.run("--machine", "svc-9").stdout
    machine.uname(host="bad host")
    out = machine.run().stdout
    assert "BRAIN_MACHINE=" not in out and "run this again with --machine" in out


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
def test_a_home_install_is_one_line_that_stops_at_its_first_failure(machine):
    """Pasted as it is printed: each step runs only once the one before it ended well."""
    home = section(machine.run().stdout, "2. In your home")
    steps = ("mkdir", "curl", "sha256sum", "tar", "chmod", "ln")
    for n, fails in enumerate(steps):
        machine.log.unlink(missing_ok=True)
        for tool in steps:
            machine.stub(tool, "exit 1" if tool == fails else "exit 0")
        r = subprocess.run([SH, "-c", home.splitlines()[0]], env=machine.env, capture_output=True, text=True, timeout=30)
        assert r.returncode == 1 and [c.split(" ")[0] for c in machine.calls()] == list(steps[:n + 1])


@needs_posix
def test_the_path_line_is_printed_only_where_the_path_lacks_the_folder(machine):
    machine.env["PATH"] += f":{machine.home}/.local/bin"
    assert "export PATH=" not in machine.run().stdout


@needs_posix
def test_tools_installed_and_off_the_path_get_the_path_line_before_the_gestures(machine):
    machine.complete()
    (machine.bin / "gh").unlink()
    machine.stub("gh", where=machine.home / ".local" / "bin")
    out = machine.run().stdout
    assert "== 2. In your home" not in out
    assert out.index('\nexport PATH="$HOME/.local/bin:$PATH"\n') < out.index("1. [done] sudo")


@needs_posix
def test_the_engine_s_clone_line_works_again_after_a_tag_mistyped(machine, tmp_path):
    git = {**os.environ, "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@x", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@x"}
    source, engine = tmp_path / "source", tmp_path / "an engine"
    for args in (("init", "-q", str(source)), ("-C", str(source), "commit", "-q", "--allow-empty", "-m", "first"),
                 ("-C", str(source), "tag", "-a", "v1.2.3", "-m", "v1.2.3")):
        subprocess.run(["git", *args], env=git, check=True, timeout=30)
    out = machine.run("--engine-dir", str(engine), "--tag", "v1.2.3").stdout
    line = next(ln.strip() for ln in out.splitlines() if "git clone -n" in ln).replace(
        "https://github.com/RoJLD/brain.git", source.as_uri())
    ran = [subprocess.run([SH, "-c", text], env=git, capture_output=True, text=True, timeout=30)
           for text in (line.replace("v1.2.3", "v1.2.4"), line, line)]
    assert [r.returncode for r in ran] == [1, 0, 0] and "v1.2.4" in ran[0].stderr
    assert not any("not a commit" in r.stderr for r in ran)


@needs_posix
def test_the_login_file_s_lines_take_no_example_and_no_neighbour(machine):
    """The name's line, after a last line with no newline; the topic with nothing after its = is not set."""
    f = machine.home / ".profile"
    f.write_text("export A=1", encoding="utf-8")
    out = machine.run("--machine", "box1").stdout
    line = next(ln.strip() for ln in out.splitlines() if "BRAIN_MACHINE=box1" in ln)
    subprocess.run([SH, "-c", line], env=machine.env, check=True, timeout=30)
    assert f.read_text(encoding="utf-8").splitlines() == ["export A=1", "export BRAIN_MACHINE=box1"]
    assert "<your topic>" not in out
    machine.complete()
    f.write_text("export BRAIN_NTFY_TOPIC=\n", encoding="utf-8")
    assert "6. [todo] arming" in machine.run().stdout


@needs_posix
def test_the_identity_line_asks_and_is_brain_launch_s(machine):
    """No example that git would take for a name: the line asks, and Enter keeps what is set."""
    from brain import launch
    out = machine.run().stdout
    assert f"   {launch.TYPE_NAME}" in out.splitlines() and "you@example.com" not in out and "Your Name" not in out


@needs_posix
def test_the_seat_s_example_is_no_alias(machine):
    from brain import provenance
    out = machine.run().stdout
    words = re.findall(r"brain seat set (\S+) --default", out)
    assert len(words) == 2 and not any(provenance.safe_alias(w) for w in words)


@needs_posix
def test_wget_alone_downloads_with_wget(machine):
    machine.stub("wget")
    home = section(machine.run().stdout, "2. In your home")
    assert "wget -qO " in home and "curl" not in home


# ---------------------------------------------------------------- the review's cases

@needs_posix
def test_a_pwsh_without_icu_is_missing_and_icu_joins_the_root_line(machine):
    """A pwsh found but unable to start (no ICU) is not ready: on Alpine and on glibc alike."""
    machine.complete()
    for lib in machine.root.rglob("libicuuc.so.*"):
        lib.unlink()
    r = machine.run()
    assert r.returncode == 1
    assert "missing  ICU: pwsh does not start without it; in the root line (libicu-dev)" in r.stdout
    assert section(r.stdout, "1. As root").strip() == "sudo sh -c 'apt-get update && apt-get install -y libicu-dev'"
    machine.os_release(ALPINE)
    machine.stub("apk")
    (machine.bin / "apt-get").unlink()
    assert "apk add icu-libs" in section(machine.run().stdout, "1. As root")


@needs_posix
def test_versions_are_read_from_their_folders_never_by_starting_pwsh_or_gh(machine):
    machine.complete()
    share = machine.home / ".local" / "share"
    for name, real in (("pwsh", machine.stub("pwsh", where=share / "powershell" / "7.6.11")),
                       ("gh", machine.stub("gh", where=share / "gh" / "gh_2.106.1_linux_amd64" / "bin"))):
        (machine.bin / name).unlink()
        (machine.bin / name).symlink_to(real)
    r = machine.run()
    assert f"ok       pwsh 7.6.11 ({machine.bin / 'pwsh'})" in r.stdout
    assert f"ok       gh 2.106.1 ({machine.bin / 'gh'})" in r.stdout
    assert not [c for c in machine.calls() if c.startswith(("pwsh", "gh"))]


@needs_posix
def test_the_github_login_is_read_from_gh_s_hosts_file(machine):
    machine.complete()
    (machine.home / ".config" / "gh" / "hosts.yml").write_text("# none\n", encoding="utf-8")
    assert "2. [todo] the GitHub login" in machine.run().stdout
    machine.env["GH_TOKEN"] = "x"
    assert "2. [done] the GitHub login" in machine.run().stdout


@needs_posix
def test_the_token_s_line_is_printed_as_brain_launch_prints_it(machine):
    from brain import launch
    assert f"   {launch.TYPE_TOKEN}" in machine.run().stdout.splitlines()


@needs_posix
def test_a_relative_personal_folder_is_made_absolute(machine):
    out = machine.run("--personal", "rel/brain", "--engine-dir", "eng").stdout
    assert f"gpg.ssh.allowedSignersFile={machine.tmp}/rel/brain/allowed_signers" in out
    assert f"git -C {machine.tmp}/eng " in out
    assert f"-Personal {machine.tmp}/rel/brain" in out


@needs_posix
def test_the_newest_remote_claude_is_taken(machine):
    machine.complete()
    (machine.bin / "claude").unlink()
    remote = machine.home / ".claude" / "remote" / "ccd-cli"
    machine.stub("claude", where=remote / "2.9.0")
    newest = machine.stub("claude", where=remote / "2.10.0")
    same = machine.stub("claude", where=remote / "2.10")         # the same version as 2.10.0: the newer file wins
    os.utime(same, (1_900_000_000, 1_900_000_000))
    os.utime(newest, (2_000_000_000, 2_000_000_000))
    assert f"ok       claude {newest}" in machine.run().stdout


@needs_posix
def test_the_apps_own_remote_names_are_read_the_newest_runnable_first(machine):
    """A remote host, 2026-12-11 (wi-brain-installer-claude-cli-desktop): the app names each copy
    <version>-<build hex id>, the program itself, not a folder holding claude."""
    machine.complete()
    (machine.bin / "claude").unlink()
    remote = machine.home / ".claude" / "remote" / "ccd-cli"
    machine.stub("2.1.335-4bf1cf401f44", where=remote)
    # two builds of one version: the newer file wins, here the one after the other in the glob's order
    older_build = machine.stub("2.1.345-0cb6427fc088", where=remote)
    os.utime(older_build, (1_900_000_000, 1_900_000_000))
    newest = machine.stub("2.1.345-1cb6427fc088", where=remote)
    os.utime(newest, (2_000_000_000, 2_000_000_000))
    machine.stub("2.1.346-5cb6427fc088", where=remote).chmod(0o644)    # one this user cannot run is never taken
    machine.stub("claude", where=remote / "2.1.347").chmod(0o644)
    (remote / "2.1.348-6cb6427fc088").mkdir()                          # an empty version folder is skipped
    machine.stub("2.1.349-partial", where=remote)                      # a suffix that is no hex build id
    machine.stub("2.1.350-abc", where=remote)                          # one too short to be a build id
    machine.stub("2.1.351.1.2", where=remote)                          # five numbers: no version for install.ps1
    machine.stub("12345678901", where=remote)                          # a number install.ps1 cannot hold
    out = machine.run().stdout
    assert f"ok       claude {newest}" in out
    assert f"install.ps1 -Claude {newest}" in out
    os.utime(older_build, (2_100_000_000, 2_100_000_000))
    assert f"ok       claude {older_build}" in machine.run().stdout   # the mtime decides, not the order
    machine.stub("V2.1.400", where=remote)                             # a capital V, as install.ps1 reads it
    assert f"ok       claude {remote / 'V2.1.400'}" in machine.run().stdout


@needs_posix
def test_no_runnable_remote_claude_is_reported_missing(machine):
    machine.complete()
    (machine.bin / "claude").unlink()
    remote = machine.home / ".claude" / "remote" / "ccd-cli"
    machine.stub("2.1.345-0cb6427fc088", where=remote).chmod(0o644)
    (remote / "2.1.346").mkdir()
    assert "missing  claude (optional)" in machine.run().stdout


@needs_posix
def test_the_login_file_is_the_one_bash_reads(machine):
    """A ~/.bash_profile hides ~/.profile from a login bash: the name and the topic go there, and are read there."""
    machine.complete()
    del machine.env["BRAIN_MACHINE"]
    (machine.home / ".profile").unlink()
    (machine.home / ".bash_profile").write_text("export BRAIN_NTFY_TOPIC=t\n", encoding="utf-8")
    out = machine.run().stdout
    assert f">> {machine.home / '.bash_profile'} && . {machine.home / '.bash_profile'}" in out
    assert "in ~/.bash_profile (what a login shell reads)" in out
    assert "6. [done] arming the alerts pass" in out


@needs_posix
def test_lingering_read_from_systemd_s_file_without_a_session(machine):
    machine.complete()
    machine.stub("loginctl", "exit 1")   # no logind session for this user (su -, sudo -iu)
    (machine.root / "run" / "systemd" / "system").mkdir(parents=True)
    r = machine.run()
    assert section(r.stdout, "1. As root").strip() == "sudo sh -c 'loginctl enable-linger u'"
    (machine.root / "var" / "lib" / "systemd" / "linger").mkdir(parents=True)
    (machine.root / "var" / "lib" / "systemd" / "linger" / "u").write_text("", encoding="utf-8")
    assert "ok       lingering on" in machine.run().stdout


@needs_posix
def test_the_alerts_pass_is_not_armed_without_a_scheduler(machine):
    machine.complete()
    machine.stub("loginctl", "exit 1")
    out = machine.run().stdout
    assert "missing  crontab" in out and "apt-get install -y cron" in out
    assert "6. [todo] arming the alerts pass" in out and "a scheduler: the crontab" in out


@needs_posix
def test_an_unknown_package_manager_gets_prose_not_a_command(machine):
    out = machine.run().stdout
    assert "== 1. As root: no package manager known here ==" in out
    assert "install these packages with the package manager of your distribution: git python3" in out
    assert "sh -c" not in out


@needs_posix
def test_macos_says_it_has_no_scheduler_and_names_homebrew(machine):
    machine.uname(kernel="Darwin", arch="arm64")
    machine.os_release("")
    machine.stub("brew")
    machine.stub("crontab")
    out = machine.run().stdout
    assert "== Homebrew (no sudo) ==\nbrew install git python" in out
    assert "warn     brain schedule has no macOS scheduler yet" in out
    assert "== 2. In your home" not in out and "sudo sh -c" not in out


@needs_posix
def test_no_printed_command_carries_a_comment_or_a_placeholder_in_angle_brackets(machine):
    """Pasted into zsh (no interactivecomments) a trailing # becomes arguments; sh reads <x> as a redirection."""
    machine.stub("apt-get")
    machine.stub("sudo")
    out = machine.run("--personal", str(machine.home / "brain")).stdout
    commands = [line.strip() for line in out.splitlines()
                if re.match(r"\s*(sudo |sh -c|su -c|mkdir |curl |wget |printf |tar |chmod |git |gh |pwsh |brain |exec )",
                            line)]
    assert len(commands) > 10
    for command in commands:
        assert " #" not in command and not re.search(r"<[a-z ]+>", command), command


@needs_posix
def test_the_printed_tag_check_takes_only_an_ssh_signature_of_that_tag(machine):
    """The line runs as it is pasted: git's exit code says nothing (0 for an OpenPGP signature the keyring knows)."""
    out = machine.run("--personal", str(machine.home / "my brain"), "--tag", "v1.2.3").stdout
    line = next(x.strip() for x in out.splitlines() if "verify-tag" in x)
    assert "gpg.ssh.program=ssh-keygen" in line

    def pasted(tag: str, said: str) -> str:
        machine.stub("git", f'case "$*" in *cat-file*) printf "object 0\\ntype commit\\ntag {tag}\\n" ;;'
                            f" *verify-tag*) echo '{said}' >&2 ;; esac")
        return subprocess.run([SH, "-c", line], env=machine.env, capture_output=True, text=True, timeout=30).stdout
    good = 'Good "git" signature for ada with ED25519 key SHA256:x'
    assert pasted("v1.2.3", good) == good + "\n"
    assert pasted("v1.2.3", "[GNUPG:] GOODSIG 0 someone") .startswith("NOT verified")
    assert pasted("v1.2.2", good) .startswith("NOT verified")   # another tag's object under this name


@needs_posix
def test_a_restart_that_waits_is_said_with_what_asked_for_it(machine):
    machine.complete()
    assert "waits for a restart" not in machine.run().stdout
    run = machine.root / "run"
    run.mkdir()
    (run / "reboot-required").write_text("*** System restart required ***\n", encoding="utf-8")
    assert "warn     this machine waits for a restart: restart it" in machine.run().stdout
    (run / "reboot-required.pkgs").write_text("linux-base\nlibc6\nlinux-base\n", encoding="utf-8")
    r = machine.run()
    assert "waits for a restart (linux-base libc6): restart it" in r.stdout and r.returncode == 0


@needs_posix
def test_a_tmp_held_in_memory_is_said_with_its_size(machine):
    machine.complete()
    mounts = machine.root / "proc" / "mounts"
    mounts.parent.mkdir()
    mounts.write_text("/dev/sda1 / ext4 rw 0 0\n", encoding="utf-8")
    assert "/tmp is in memory" not in machine.run().stdout
    mounts.write_text("/dev/sda1 / ext4 rw 0 0\ntmpfs /tmp tmpfs rw,nosuid 0 0\n", encoding="utf-8")
    assert "warn     /tmp is in memory (tmpfs): what fills it" in machine.run().stdout   # no df: no size
    machine.stub("df", "echo 'Filesystem 1024-blocks Used Available Capacity Mounted on'; "
                       "echo 'tmpfs 4194304 0 4194304 0% /tmp'")
    r = machine.run()
    assert "/tmp is in memory (tmpfs, 4096 MB at most): what fills it" in r.stdout and r.returncode == 0
