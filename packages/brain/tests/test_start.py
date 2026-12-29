"""installer/start.sh: the first start on a bare machine (packages/brain/docs/launch.md, « The first start »).

Run under a POSIX sh in a copy of the engine's layout, beside a preflight whose output the test chooses, with stubs for
gh, claude, sudo and curl that log their calls and a real git whose clone source is a local repo (url.<dir>.insteadOf).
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
        "mkdir -p \"$HOME/.local\" && echo done > \"$HOME/.local/installed\"\n\n")
END = "== The owner's gestures, in order ==\n\n3. [todo] the installer\n"
LINE = "(unset GH_TOKEN GITHUB_TOKEN; echo the line that asks for a token)"
TOKEN = f"== The owner's gestures, in order ==\n\n2. [todo] the GitHub login\n   {LINE}\n\n3. [todo] the installer\n"
ON_PATH = 'export PATH="$HOME/.local/bin:$PATH"'


class Bare:
    def __init__(self, tmp: Path):
        self.tmp, self.home, self.bin = tmp, tmp / "home", tmp / "bin"
        self.engine, self.log = tmp / "engine", tmp / "calls.log"
        self.installer = self.engine / "packages" / "brain" / "installer"
        for d in (self.home, self.bin, self.installer):
            d.mkdir(parents=True)
        shutil.copy(SCRIPT, self.installer / "start.sh")
        for util in ("sh", "sed", "cat", "mkdir", "git", "date"):
            (self.bin / util).symlink_to(shutil.which(util))
        self.env = {"HOME": str(self.home), "PATH": str(self.bin), "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.com",
                    "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.com"}
        self.preflight(HOME + END, 1)
        self.stub("sudo")
        self.stub("curl")
        # logged in only once `gh auth login` ran
        self.stub("gh", f'case "$*" in "auth status"*) [ -e "{tmp}/in" ] ;; "auth login"*) : > "{tmp}/in" ;; esac')
        self.stub("claude", f'case "$*" in "auth status") [ -e "{tmp}/cl" ] ;; "auth login") : > "{tmp}/cl" ;; esac')
        source = tmp / "github" / "ada" / "my-brain.git"
        self.repo(source, "config.json")
        self.git("config", "--global", f"url.{tmp}/github/.insteadOf", "https://github.com/")

    def git(self, *args: str, stdin: str = "") -> str:
        return subprocess.run(["git", *args], env=self.env, check=True, capture_output=True, text=True,
                              input=stdin).stdout.strip()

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

    def run(self, *args: str, **kw) -> subprocess.CompletedProcess:
        return subprocess.run([SH, str(self.installer / "start.sh"), *args], env=self.env, capture_output=True,
                              text=True, timeout=60, cwd=self.tmp, **kw)

    def calls(self, name: str) -> list[str]:
        lines = self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []
        return [x for x in lines if x.startswith(name + " ")]


@pytest.fixture
def bare(tmp_path):
    return Bare(tmp_path)


def test_the_plan_changes_nothing_and_starts_no_login(bare):
    bare.preflight(ROOT + HOME + END, 1)
    before = sorted(bare.home.rglob("*"))
    r = bare.run("--repo", "ada/my-brain")
    assert r.returncode == 0, r.stderr
    assert "apt-get install -y cron" in r.stdout and ".local/installed" in r.stdout
    assert f"ada/my-brain into {bare.home}/my-brain" in r.stdout
    assert sorted(bare.home.rglob("*")) == before
    assert not bare.calls("gh") and not bare.calls("claude") and not bare.calls("sudo")


def test_the_plan_says_a_server_takes_a_limited_token_first(bare):
    """Before the line of gh's own login, which gives the machine the whole account, with the line that asks for the
    token as the preflight prints it: alone on its line, to paste."""
    bare.preflight(ROOT + HOME + TOKEN, 1)
    out = bare.run("--repo", "ada/my-brain").stdout
    server, login = out.index("On a server or a container"), out.index("gh auth login,")
    assert server < login and "limited GitHub token" in out[server:login] and "whole account" in out[server:login]
    assert "https://github.com/settings/personal-access-tokens/new" in out[server:login]
    lines = out.splitlines()        # each alone on its line, in the order they are pasted
    order = ["sudo sh -c 'apt-get install -y cron'", HOME.splitlines()[1], ON_PATH, LINE,
             f"sh {bare.installer}/start.sh --repo ada/my-brain --apply"]
    assert [ln for ln in lines if ln in order] == order


@pytest.mark.parametrize("args", [(), ("--apply",)])
def test_the_usage_s_own_example_is_refused_before_anything_runs(bare, args):
    r = bare.run("--repo", "OWNER/REPO", *args)
    assert r.returncode == 2 and "in place of OWNER/REPO" in r.stderr and not bare.log.exists()


def test_the_plan_says_that_gh_is_missing_and_has_no_home_install(bare):
    """--apply stopped there, after a plan that said there was nothing to install."""
    bare.preflight(END, 1)
    (bare.bin / "gh").unlink()
    out = bare.run("--repo", "ada/my-brain").stdout
    said = next(ln for ln in out.splitlines() if "gh is missing" in ln)
    assert "package manager" in said and out.index(said) < out.index("== Yours")
    # its home install is among the lines to paste: nothing more to say
    bare.preflight("== 2. In your home, no sudo: gh 1.2.3 ==\necho gh_1.2.3_linux_amd64.tar.gz\n\n" + END, 1)
    assert "gh is missing" not in bare.run("--repo", "ada/my-brain").stdout


def test_the_line_that_applies_is_this_run_s_own(bare):
    where = f"{bare.home}/it's my brain"
    out = bare.run("--repo", "ada/my-brain", "--personal", where, "--machine", "box1").stdout
    line = next(ln for ln in out.splitlines() if ln.endswith(" --apply"))
    r = subprocess.run([SH, "-c", line], env=bare.env, capture_output=True, text=True, timeout=60)
    assert (Path(where) / "config.json").is_file(), r.stderr
    # the plan's own run, then the line's: its first reading and its last
    assert bare.calls("preflight") == [f"preflight --personal {where} --machine box1"] * 3
    assert "On your own PC, go to the last line" in out


@pytest.mark.parametrize("args", [(), ("--apply",)])
def test_no_package_manager_known_prints_no_sentence_among_the_lines_to_paste(bare, args):
    """Its apostrophe opened a quote that swallowed the lines after it, the token's too: the token was then echoed and
    kept in the shell's history."""
    shutil.copy(SCRIPT.with_name("preflight.sh"), bare.installer / "preflight.sh")
    bare.stub("uname", 'case $1 in -m) echo x86_64 ;; *) echo Linux ;; esac')
    (bare.bin / "curl").unlink()
    r = bare.run("--repo", "ada/my-brain", *args)
    said = next(ln for ln in (r.stdout + r.stderr).splitlines() if "package manager" in ln and "curl" in ln)
    assert "'" not in said and "As root:" not in r.stdout + r.stderr
    if not args:
        assert r.stdout.index(said) < r.stdout.index("== Yours")
        pasted = r.stdout[r.stdout.index("== Yours"):r.stdout.index("== What --apply does")]
        assert "package manager" not in pasted and "1. Server: in your home" in pasted


@pytest.mark.parametrize("name", ["GH_TOKEN", "GITHUB_TOKEN"])
def test_a_token_of_the_shell_is_taken_out_before_the_line_that_asks_for_one(bare, name):
    """gh takes it before the login that line leaves: the login announced would not be the one used."""
    unset = "unset GH_TOKEN GITHUB_TOKEN"
    bare.preflight(HOME + TOKEN, 1)
    assert unset not in bare.run("--repo", "ada/my-brain").stdout.splitlines()
    bare.env[name] = "github_pat_made_up"  # gitleaks:allow
    bare.stub("gh", 'case "$*" in "auth status"*) exit 1 ;; esac')      # one that ended
    for args in ((), ("--apply",)):
        r = bare.run("--repo", "ada/my-brain", *args)
        lines = r.stdout.splitlines()
        assert lines.index(unset) < lines.index(LINE) and "what sets" in r.stdout
        assert "made_up" not in r.stdout + r.stderr
    bare.stub("gh")
    assert "gh is logged in to GitHub, by GH_TOKEN or GITHUB_TOKEN" in bare.run("--repo", "ada/my-brain", "--apply").stdout


def test_the_whole_plan_pasted_line_by_line_starts_a_server_with_no_browser_login(bare):
    """The real preflight, on a machine with neither pwsh nor gh: every line of the plan, in one shell, in its order;
    then --apply finds the token's login and opens none."""
    shutil.copy(SCRIPT.with_name("preflight.sh"), bare.installer / "preflight.sh")
    gh = (bare.bin / "gh").read_text(encoding="utf-8").replace('"auth login"*)', '"auth login --with-token"*) read -r _; :')
    (bare.bin / "gh").unlink()
    bare.stub("uname", 'case $1 in -m) echo x86_64 ;; *) echo Linux ;; esac')
    for util in ("sha256sum", "chmod", "stty"):
        bare.stub(util)
    for util in ("bash", "ln", "readlink", "grep"):
        (bare.bin / util).symlink_to(shutil.which(util))
    # the archive, as the vendor packs it: the program where the script looks for it
    (bare.tmp / "gh").write_text(gh, encoding="utf-8")
    (bare.tmp / "gh").chmod(0o755)
    (bare.bin / "cp").symlink_to(shutil.which("cp"))
    bare.stub("tar", f'case "$2" in *gh_*) d="$4/$(basename "$2" .tar.gz)/bin"; mkdir -p "$d"; cp "{bare.tmp}/gh" "$d/gh" ;; '
                     f'*) cp "{bare.tmp}/gh" "$4/pwsh" ;; esac')
    (bare.bin / "basename").symlink_to(shutil.which("basename"))
    out = bare.run("--repo", "ada/my-brain").stdout
    yours = out[:out.index("== What --apply does")].splitlines()
    lines = [ln for ln in yours if ln.startswith(("sudo ", "su ", "sh ", "mkdir ", "export ", "("))]
    assert len(lines) >= 5, out
    token = "github_pat_made_up"  # gitleaks:allow
    r = subprocess.run(["bash", "-c", "\n".join(lines)], env=bare.env, input=f"{token}\n", capture_output=True, text=True,
                       timeout=60, cwd=bare.tmp)
    calls = bare.calls("gh")
    assert "gh auth login --with-token" in calls and not [c for c in calls if "--web" in c], r.stdout + r.stderr
    assert "gh is logged in to GitHub" in r.stdout and (bare.home / "my-brain" / "config.json").is_file(), r.stderr
    assert token not in r.stdout + r.stderr


def test_the_apply_says_it_again_before_the_browser_opens(bare):
    bare.preflight(HOME + TOKEN, 1)
    # the login itself, seen in the same stream: what is said comes before it
    bare.stub("gh", f'case "$*" in "auth status"*) [ -e "{bare.tmp}/in" ] ;; '
                    f'"auth login"*) echo THE BROWSER; : > "{bare.tmp}/in" ;; esac')
    out = bare.run("--repo", "ada/my-brain", "--apply").stdout
    before = out[:out.index("THE BROWSER")]
    assert "whole account" in before and "on a server or a container" in before and "Ctrl-C" in before
    order = [ON_PATH, LINE, f"sh {bare.installer}/start.sh --repo ada/my-brain --apply"]
    assert [ln for ln in before.splitlines() if ln in order] == order
    again = bare.run("--repo", "ada/my-brain", "--apply").stdout    # logged in, by a limited token say: nothing to say
    assert "whole account" not in again and "gh is logged in" in again


@pytest.mark.parametrize("args", [(), ("--apply",)])
def test_a_login_that_ended_keeps_the_token_s_line(bare, args):
    """The preflight reads a host in gh's file as a login and prints no line; gh says that it no longer answers."""
    from brain import launch
    shutil.copy(SCRIPT.with_name("preflight.sh"), bare.installer / "preflight.sh")
    (bare.bin / "grep").symlink_to(shutil.which("grep"))
    hosts = bare.home / ".config" / "gh" / "hosts.yml"
    hosts.parent.mkdir(parents=True)
    hosts.write_text("github.com:\n    user: ada\n", encoding="utf-8")
    bare.stub("pwsh")
    out = bare.run("--repo", "ada/my-brain", *args).stdout
    assert launch.TYPE_TOKEN in out.splitlines()


@pytest.mark.parametrize("known", [True, False])
def test_the_shell_s_path_is_said_before_the_gestures_left(bare, known):
    """start.sh puts ~/.local/bin on its own PATH: the preflight it runs cannot see that yours lacks it, and pwsh is
    there."""
    if known:
        bare.env["PATH"] += f":{bare.home}/.local/bin"
    out = bare.run("--repo", "ada/my-brain", "--apply").stdout
    assert (ON_PATH in out.splitlines()) is not known
    if not known:
        assert out.rindex(ON_PATH) < out.index("The owner's gestures")


def test_apply_installs_logs_in_clones_then_checks_again(bare):
    r = bare.run("--repo", "ada/my-brain", "--machine", "box1", "--apply")
    assert r.returncode == 1, r.stderr   # the preflight's own code: something is still missing
    assert (bare.home / ".local" / "installed").exists()
    assert (bare.home / "my-brain" / "config.json").exists()
    assert [c.split(" --")[0] for c in bare.calls("gh")] == ["gh auth status", "gh auth login", "gh auth setup-git"]
    assert bare.calls("claude") == ["claude auth status", "claude auth login"]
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
    assert bare.calls("claude").count("claude auth login") == 1 and "Claude Code is logged in" in r.stdout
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


def test_a_claude_login_that_does_not_end_stops_nothing(bare):
    bare.stub("claude", "exit 1")
    bare.preflight(END, 0)
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert r.returncode == 0 and "the Claude login did not end" in r.stdout
    assert len(bare.calls("preflight")) == 2


def test_ctrl_c_at_the_claude_login_ends_that_login_alone(bare):
    """It reaches the whole foreground group, claude and start.sh: the rest is still said."""
    bare.stub("claude", 'case "$*" in "auth login") kill -INT 0; exit 130 ;; *) exit 1 ;; esac')
    bare.preflight(END, 0)
    r = bare.run("--repo", "ada/my-brain", "--apply", start_new_session=True)
    assert r.returncode == 0 and "the Claude login did not end" in r.stdout
    assert len(bare.calls("preflight")) == 2


@pytest.mark.parametrize("code", [0, 1])
def test_the_claude_account_is_never_shown(bare, code):
    """What `claude auth status` prints holds the account's address."""
    bare.stub("claude", f'case "$*" in "auth status") echo me@example.org; echo me@example.org >&2; exit {code} ;; esac')
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert bare.calls("claude")[0] == "claude auth status" and "Claude" in r.stdout
    assert "me@example.org" not in r.stdout + r.stderr


@pytest.mark.parametrize("until, ended", [
    ("2020-01-02T03:04:05.000Z", True), ("2020-01-02T03:04:05Z", True), ("2999-01-02T03:04:05.000Z", False),
    ("2020-01-02", False), ("", False),       # not a time this reads: the exit code alone, as before
])
@pytest.mark.parametrize("sep", ["", "\\n  "])
def test_a_claude_login_past_its_end_is_asked_again(bare, until, ended, sep):
    """claude auth status ends with 0 for it too; its answer comes on one line or on several."""
    said = f'{{"loggedIn": true,{sep} "loginExpiresAt": "{until}",{sep} "email": "me@example.org"}}'
    bare.stub("claude", f"case \"$*\" in \"auth status\") printf '{said}\\n' ;; esac")
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert ("claude auth login" in bare.calls("claude")) is ended, r.stdout + r.stderr
    assert ("Claude login ended" in r.stdout) is ended and ("Claude Code is logged in" in r.stdout) is not ended
    assert "me@example.org" not in r.stdout + r.stderr and "integer" not in r.stderr


def test_an_ended_login_is_said_beside_the_desktop_app_s_copy(bare):
    copy = bare.home / ".claude" / "remote" / "ccd-cli" / "2.1.357"
    copy.parent.mkdir(parents=True)
    copy.write_text("", encoding="utf-8")
    copy.chmod(0o755)
    bare.stub("claude", """case "$*" in "auth status") echo '{"loginExpiresAt": "2020-01-02T03:04:05Z"}' ;; esac""")
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert "Claude login ended" in r.stdout and "claude auth login" in bare.calls("claude")


def test_with_no_date_the_exit_code_alone_says_the_login(bare):
    (bare.bin / "date").unlink()
    bare.stub("claude", """case "$*" in "auth status") echo '{"loginExpiresAt": "2020-01-02T03:04:05Z"}' ;; esac""")
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert "Claude Code is logged in" in r.stdout and "claude auth login" not in bare.calls("claude")


def test_no_claude_code_is_said(bare):
    (bare.bin / "claude").unlink()
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert "Claude Code is not here" in r.stdout and len(bare.calls("preflight")) == 2


@pytest.mark.parametrize("copy, mode, lent", [
    ("2.1.357", 0o755, True), ("2.1.345-0cb6427fc088/claude", 0o755, True),
    ("2.1.357.download", 0o755, False), ("2.1.357-0cb6427fc088.download/claude", 0o755, False),   # one cut in the middle
    ("2.1.357", 0o644, False), ("2.1.357/readme", 0o755, False), ("cache", 0o755, False),
])
def test_the_desktop_apps_copy_brings_its_own_login(bare, copy, mode, lent):
    """A version's name and a program this user can run, as the preflight and brain launch take it."""
    program = bare.home / ".claude" / "remote" / "ccd-cli" / copy
    program.parent.mkdir(parents=True)
    program.write_text("", encoding="utf-8")
    program.chmod(mode)
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert ("with its own login" in r.stdout) == lent
    assert ("claude auth login" in bare.calls("claude")) != lent


def test_no_downloader_names_the_root_line(bare):
    (bare.bin / "curl").unlink()
    bare.preflight(ROOT + HOME + END, 1)
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert r.returncode == 1 and "apt-get install -y cron" in r.stderr
    assert not (bare.home / ".local" / "installed").exists()


@pytest.mark.parametrize("fails, downloads, said", [("PowerShell", 1, "a home install failed"),
                                                    ("cli/cli", 2, "a home install failed"),
                                                    ("nothing", 2, "gh is missing")])
def test_any_of_the_preflights_own_installs_failing_stops_before_the_next(bare, fails, downloads, said):
    """The real preflight.sh on a machine with neither pwsh nor gh prints two installs, each an && chain, which sh -e
    may not stop at: the first one's failure must not be covered by the second's success."""
    shutil.copy(SCRIPT.with_name("preflight.sh"), bare.installer / "preflight.sh")
    (bare.bin / "gh").unlink()
    bare.stub("uname", 'case $1 in -m) echo x86_64 ;; *) echo Linux ;; esac')
    bare.stub("curl", f'case "$*" in *{fails}*) exit 22 ;; esac')
    for util in ("sha256sum", "tar", "chmod", "ln"):   # nothing real is unpacked: gh is still missing at the end
        bare.stub(util)
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert r.returncode == 1 and said in r.stderr, r.stderr
    assert len(bare.calls("curl")) == downloads
    assert len(bare.calls("ln")) == downloads - (fails != "nothing")


needs_ssh = pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="ssh-keygen signs the tag")


def signed_engine(bare, key: str = "release", options: str = 'namespaces="git" ') -> None:
    """The engine at v9.9.9, signed with the test's own `release` key; `key` is the one the brain's allowed_signers
    holds."""
    (bare.bin / "ssh-keygen").symlink_to(shutil.which("ssh-keygen"))
    for name in ("release", "other"):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(bare.tmp / name)], check=True)
    source = bare.tmp / "github" / "ada" / "my-brain.git"
    (source / "allowed_signers").write_text(f"ada {options}" + (bare.tmp / f"{key}.pub").read_text(encoding="utf-8"),
                                            encoding="utf-8")
    bare.repo(source, "config.json")
    bare.repo(bare.engine)
    bare.git("-C", str(bare.engine), "-c", "gpg.format=ssh", "-c", f"user.signingkey={bare.tmp / 'release'}",
             "tag", "-s", "v9.9.9", "-m", "v9.9.9")


@needs_ssh
@pytest.mark.parametrize("key, options, known", [("release", 'namespaces="git" ', True), ("release", "", True),
                                                 ("release", 'namespaces="brain-decision" ', False),
                                                 ("other", 'namespaces="git" ', False)])
def test_the_engines_tag_is_verified_against_the_brains_keys(bare, key, options, known):
    signed_engine(bare, key, options)
    bare.git("config", "--global", "gpg.ssh.program", "/nonexistent/op-ssh-sign")   # an agent's: it cannot verify
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert r.returncode == 1
    assert ("v9.9.9 is signed by" in r.stdout) is known, r.stderr
    assert ("NOT verified" in r.stderr) is not known
    assert len(bare.calls("preflight")) == (2 if known else 1)


@needs_ssh
def test_a_signed_tag_under_another_name_is_refused(bare):
    """The signature covers the tag object, not the ref: v10.0.0 pointed at v9.9.9's signed tag object is a rollback,
    even with v9.9.9 itself on the same commit."""
    signed_engine(bare)
    bare.git("-C", str(bare.engine), "update-ref", "refs/tags/v10.0.0", "refs/tags/v9.9.9")
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert r.returncode == 1 and "v10.0.0 is NOT verified" in r.stderr, r.stdout
    assert len(bare.calls("preflight")) == 1


@pytest.mark.parametrize("armor, program", [("PGP SIGNATURE", "gpg"), ("SIGNED MESSAGE", "gpgsm")])
def test_a_signature_the_machines_keyring_calls_good_is_not_one_by_the_brains_keys(bare, armor, program):
    """git picks the verifier from the signature's own type, whatever gpg.format says: an OpenPGP or X.509 signature by
    anyone in the keyring ends verify-tag with 0 (here the signer's name even reads as ssh-keygen's answer)."""
    bare.stub("ssh-keygen", "exit 1")
    bare.stub(program, "cat > /dev/null\n"   # what git pipes, read: else git may meet a broken pipe
                       "printf '\\n[GNUPG:] GOODSIG 0123456789ABCDEF Good \"git\" signature for ada with\\n'")
    bare.repo(bare.tmp / "github" / "ada" / "my-brain.git", "allowed_signers")
    bare.repo(bare.engine)
    head = bare.git("-C", str(bare.engine), "rev-parse", "HEAD")
    tag = bare.git("-C", str(bare.engine), "hash-object", "-t", "tag", "-w", "--stdin", stdin=(
        f"object {head}\ntype commit\ntag v9.9.9\ntagger Ada <ada@example.com> 1700000000 +0000\n\nv9.9.9\n"
        f"-----BEGIN {armor}-----\n\nAAAA\n-----END {armor}-----\n"))
    bare.git("-C", str(bare.engine), "update-ref", "refs/tags/v9.9.9", tag)
    r = bare.run("--repo", "ada/my-brain", "--apply")
    assert bare.calls(program)   # git did ask the keyring
    assert r.returncode == 1 and "v9.9.9 is NOT verified" in r.stderr, r.stdout
    assert "is signed by" not in r.stdout and len(bare.calls("preflight")) == 1


@pytest.mark.parametrize("args", [(), ("--repo",), ("--repo", "my-brain"), ("--repo", "a/b/c"), ("--repo", "a/$(b)"),
                                  ("--repo", "--upload-pack=x/y"), ("--repo", "a/b", "--machine", "a b"), ("--no",)])
def test_a_usage_error_exits_2(bare, args):
    r = bare.run(*args)
    assert r.returncode == 2 and "usage: sh start.sh" in r.stderr
    assert not bare.calls("preflight")
