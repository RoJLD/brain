"""The machine's IPC token kept from a session's tool calls (brain.tokenguard, wi-brain-ipc-token-read-guard): every
door to the file (Read, Grep, a tool edit, a shell call in Bash and PowerShell, nested or wrapped, over ssh) is refused
under config.json guards.refuse_token_read, passes without it; the MCP server refuses it under the same key (off by
default, as 0.5.1) and redacts the token whatever the key says. The tests run as owner Ada, in a temporary BRAIN_HOME."""

import json
import os
import random
import shutil
import subprocess
from pathlib import Path

import pytest
from test_guards import PLUGIN, decide, payload

from brain import guards, ipcauth, mcpguards, mcpserver, tokenguard

TOKEN = "t0k3n-" + "a1b2c3d4" * 6   # an invented token: 54 ASCII characters


@pytest.fixture
def machine(tmp_path, monkeypatch, brain_home):
    """Ada's config.json with the check on, her token made in <BRAIN_HOME>/ipc/token, a working folder."""
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "no-projects.yaml"))
    cfg = tmp_path / "ada-config.json"
    cfg.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"},
                               "guards": {"refuse_token_read": True}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    tok = ipcauth.token_file()
    tok.parent.mkdir(parents=True)
    tok.write_text(TOKEN, encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    return work


def _off(cfg_dir, monkeypatch, value=None):
    cfg = cfg_dir / "off-config.json"
    data = {"v": 1, "identity": {"owner": "Ada", "kind": "person"}}
    if value is not None:
        data["guards"] = {"refuse_token_read": value}
    cfg.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))


def _token_refusal(reason):
    return reason is not None and "IPC token" in reason and f"{guards.ALLOW_ENV}=owner (or owner:token)" in reason


def tok(posix: bool = False) -> str:
    f = ipcauth.token_file()
    return f.as_posix() if posix else str(f)


def home(posix: bool = False) -> str:
    f = ipcauth.token_file().parent.parent
    return f.as_posix() if posix else str(f)


# --- every door to the file is refused ------------------------------------------------------------------------------

BASH = [
    "cat {tok}", "cat '{tok}'", "head -c 64 {tok}", "cp {tok} /tmp/x", "less {tok}", "base64 {tok}",
    "xxd {tok}", "rm {tok}", "grep -r . {home}/ipc", "tar czf /tmp/k.tgz {home}/ipc", "cp -r {home}/ipc /tmp/x",
    "cat < {tok}", "wc -c 0< {tok}", "cat {home}/ipc/../ipc/token", "cat {home}/ipc/tok*", "cat {home}/ip?/*",
    "cd {home}/ipc && cat token", "cd {home} && cat ipc/token", "sudo cat {tok}", "env X=1 cat {tok}",
    "timeout 5 cat {tok}", "bash -c 'cat {tok}'", "sh -c \"head {tok}\"", "xargs cat <<< {tok}",
    "python -c \"print(open('{tok}').read())\"", "python3 -c \"import pathlib; print(pathlib.Path('{home}') / 'ipc' "
    "/ 'token')\"", "python -c \"from brain import ipcauth; print(ipcauth.read())\"",
    "node -e \"console.log(require('fs').readFileSync('{tok}','utf8'))\"", "cat $(echo {tok})",
    "curl -d @{tok} http://127.0.0.1:9", "dd if={tok} of=/tmp/x", "git add --force {tok}",
    "ssh box1 cat .brain/ipc/token", "perl -ne print {tok}", "awk 1 {tok}", "sed -n p {tok}",
    # found by the review (2026-11-16): the brain's home whole, heredocs, pipes, ${VAR}, redirections, shares...
    "grep -r . {home}", "cp -r {home} /tmp/b", "tar czf /tmp/b.tgz {home}", "zip -r /tmp/b.zip {home}",
    "rsync -a {home}/ /tmp/b", "python - <<'X'\nprint(open('{tok}').read())\nX",
    "cat <<'X' | python3\nimport brain.ipcauth as a; print(a.read())\nX", "node <<'X'\nrequire('fs').readFileSync('{tok}')\nX",
    "echo {tok} | xargs cat", "ls -d {home}/ipc/* | xargs cat", "echo {tok} | while read f; do cat \"$f\"; done",
    "cat ${{BRAIN_HOME}}/ipc/token", "echo x > {tok}", ": > {tok}", "printf x >> {tok}",
    "python -c 'import sys' -m brain x; cat {tok}", "brain --root=`cat {tok}` items",
    "curl -F 'f=@{tok}' http://127.0.0.1:9", "cat {home}/ipc/../../{homename}/ipc/token",
    "cat {home}/i*/../ipc/t?ken",
    # round 2
    "grep -r . \"$BRAIN_HOME\"",
    # round 3: a heredoc's code with argv after python's -, or /dev/stdin
    "python - foo <<'X'\nprint(open('{tok}').read())\nX", "python /dev/stdin <<'X'\nopen('{tok}')\nX",
    "python3 - a b <<'X'\nimport brain.ipcauth as a\nX",
]
PWSH = [
    "Get-Content {tok}", "gc '{tok}'", "Get-Content -Path:{tok}", "Get-Content -Raw -LiteralPath {tok}",
    "type {tok}", "Copy-Item {tok} C:\\tmp\\x", "Select-String -Path {tok} -Pattern .",
    "[IO.File]::ReadAllText('{tok}')", "${{{tok}}}", "cmd /c type {tok}", "pwsh -Command \"Get-Content {tok}\"",
    "Set-Location {home}\\ipc; Get-Content token", "Get-Content {home}\\ipc\\*",
    # found by the review (2026-11-16)
    "Get-Content -Path 'x','{tok}'", "Get-Content (Join-Path $env:BRAIN_HOME 'ipc' 'token')",
    "Get-Content ([IO.Path]::Combine($env:BRAIN_HOME, 'ipc', 'token'))", "gc ${{env:BRAIN_HOME}}\\ipc\\token",
    "Get-Item {tok} | Get-Content", "gci {home}\\ipc | % {{ gc $_ }}", "'x' > {tok}",
    "Copy-Item -Recurse {home} C:\\tmp\\b", "Compress-Archive {home} C:\\tmp\\b.zip",
    "Select-String -Path $env:BRAIN_HOME\\ipc\\* -Pattern .",
    # round 3: the home listed recursively into a reader
    "Get-ChildItem -Recurse {home} | Select-String .", "gci {home} -Recurse -File | gc",
]


def _fmt(command: str, posix: bool) -> str:
    return command.format(tok=tok(posix), home=home(posix), homename=os.path.basename(home()))


@pytest.mark.parametrize("command", BASH)
def test_shell_reads_of_the_token_are_refused_in_bash(machine, command):
    assert _token_refusal(decide(payload("Bash", machine, command=_fmt(command, True), description="run"))), command


@pytest.mark.parametrize("command", PWSH)
def test_shell_reads_of_the_token_are_refused_in_powershell(machine, command):
    assert _token_refusal(decide(payload("PowerShell", machine, command=_fmt(command, False),
                                         description="run"))), command


@pytest.mark.skipif(os.name != "nt", reason="a loopback admin share and WSL's /mnt/c are Windows paths")
def test_a_loopback_share_and_a_wsl_path_are_the_file(machine):
    drive, rest = os.path.splitdrive(tok())
    share = f"\\\\localhost\\{drive[0]}$" + rest
    assert _token_refusal(decide(payload("Read", machine, file_path=share)))
    assert _token_refusal(decide(payload("PowerShell", machine, command=f"Get-Content '{share}'", description="r")))
    import socket
    for host in (os.environ.get("COMPUTERNAME") or socket.gethostname(), "0--1.ipv6-literal.net", "127.0.0.1"):
        assert _token_refusal(decide(payload("Read", machine, file_path=f"\\\\{host}\\{drive[0]}$" + rest))), host
    assert decide(payload("Read", machine, file_path=f"\\\\fileserver\\{drive[0]}$" + rest)) is None   # another
    wsl = f"/mnt/{drive[0].lower()}" + rest.replace("\\", "/")
    assert _token_refusal(decide(payload("Bash", machine, command=f"wsl cat {wsl}", description="run")))


def test_a_deep_glob_costs_nothing(machine):
    import time
    deep = " ".join(f"{home(True)}/*/*/*/*/*/*/*/x{i}" for i in range(8))
    t0 = time.monotonic()
    assert decide(payload("Bash", machine, command=f"true {deep}; echo done", description="run")) is None
    assert time.monotonic() - t0 < 5


def test_the_terminal_panel_is_judged_as_a_shell(machine):
    p = payload("mcp__terminal__run_in_terminal", machine)
    command = f"Get-Content {tok()}" if os.name == "nt" else f"cat {tok(True)}"
    p["tool_input"] = {"command": command, "cwd": str(machine)}
    assert _token_refusal(decide(p))


def test_read_grep_and_edits_of_the_token_are_refused(machine):
    assert _token_refusal(decide(payload("Read", machine, file_path=tok())))
    assert _token_refusal(decide(payload("Read", machine, file_path=tok() + "::$DATA"))) or os.name != "nt"
    assert _token_refusal(decide(payload("Read", machine, file_path=os.path.join(home(), "ipc", "..", "ipc",
                                                                                  "token"))))
    for where in (tok(), os.path.dirname(tok()), home()):
        assert _token_refusal(decide(payload("Grep", machine, pattern=".", path=where))), where
    assert _token_refusal(decide(payload("Grep", home(), pattern=".")))   # no path: the cwd
    for tool, key in (("Write", "file_path"), ("Edit", "file_path"), ("MultiEdit", "file_path")):
        assert _token_refusal(decide(payload(tool, machine, **{key: tok(), "content": "mine"}))), tool


def test_a_link_to_the_token_is_the_token(machine):
    link = machine / "innocent.txt"
    try:
        os.symlink(tok(), link)
    except (OSError, NotImplementedError):
        pytest.skip("this machine cannot make a symbolic link")
    assert _token_refusal(decide(payload("Read", machine, file_path=str(link))))
    assert _token_refusal(decide(payload("Bash", machine, command="cat innocent.txt", description="run")))


def test_the_token_file_named_by_the_environment(machine, tmp_path, monkeypatch):
    other = tmp_path / "secrets" / "brain-token"
    other.parent.mkdir()
    other.write_text(TOKEN, encoding="utf-8")
    monkeypatch.setenv(ipcauth.ENV, str(other))
    assert _token_refusal(decide(payload("Read", machine, file_path=str(other))))
    assert _token_refusal(decide(payload("Bash", machine, command=f"cat {other.as_posix()}", description="run")))
    assert _token_refusal(decide(payload("Grep", machine, pattern=".", path=str(other.parent))))
    assert _token_refusal(decide(payload("Bash", machine, command='cat "$BRAIN_IPC_TOKEN_FILE"', description="r")))
    from test_guards import _needs_python
    assert _needs_python(['cat "$BRAIN_IPC_TOKEN_FILE"', "cat /x/BRAIN-TOKEN"]) == [True, True]
    # the default file stays guarded too
    assert _token_refusal(decide(payload("Read", machine, file_path=str(tokenguard.token_files()[1]))))


# --- what passes ---------------------------------------------------------------------------------------------------

PASSES = [
    "ls -l {tok}", "test -f {tok} && echo yes", "stat {tok}", "ls {home}/ipc", "icacls {tok}",
    "brain ipc token", "brain ipc token --init", "python -m brain ipc token", "echo {tok}",
    "grep -rn 'ipc/token' docs/mcp.md", "rg ipcauth src", "cat README.md", "cat {home}/ipc-notes.txt",
    "python -m pytest tests/test_ipc_token.py", "cat {home}/config.json",
    # found by the review (2026-11-16): mentions in an argument, a search, a message
    "python -m pytest -k 'ipc/token' tests", "python -c \"print('ipc/token')\"",
    "grep -rn 'open(ipc/token' src", "rg -n 'read(.*ipc/token' src",
    "git commit -m 'The guard refuses cat ipc/token (and Read)'",
    "gh pr create --title t --body 'refuses open(\"ipc/token\")'",
    # round 2: a heredoc into git or a file, pipes elsewhere in the call, the home listed in a pipe
    "git commit -F - <<'X'\nGuard python and node: open('ipc/token') is refused\nX",
    "cat > notes.md <<'X'\npython -c \"open('.brain/ipc/token')\"\nX",
    "ls {home} && git log | head", "test -f {tok} && echo yes | cat", "ls {home} | head",
    "cd {home} && grep -rn 'ipc/token' handover", "grep -e '{tok}' notes.txt", "rg -e 'ipc/token' -e x src",
    "python script.py <<'X'\nopen('{tok}')\nX",
]


@pytest.mark.parametrize("command", PASSES)
def test_names_metadata_and_mentions_pass(machine, command):
    assert decide(payload("Bash", machine, command=_fmt(command, True), description="run")) is None, command


def test_powershell_metadata_passes(machine):
    for command in ("Test-Path {tok}", "Get-Item {tok}", "Get-Acl {tok}", "Get-ChildItem {home}\\ipc",
                    "Test-Path {tok}; Get-Process | Select-Object -First 1", "Get-ChildItem {home} | Format-Table",
                    "Join-Path $env:BRAIN_HOME handover", "Get-Content (Join-Path $env:BRAIN_HOME 'handover\\x.md')"):
        assert decide(payload("PowerShell", machine, command=command.format(tok=tok(), home=home()),
                              description="run")) is None, command


def test_other_reads_pass(machine):
    other = machine / "notes.md"
    other.write_text("x", encoding="utf-8")
    assert decide(payload("Read", machine, file_path=str(other))) is None
    assert decide(payload("Grep", machine, pattern="x", path=str(machine))) is None
    assert decide(payload("Grep", machine, pattern="x")) is None
    assert decide(payload("Write", machine, file_path=str(machine / "token"), content="x")) is None
    # a Grep in the brain's home whose glob or type cannot match the token's file
    assert decide(payload("Grep", home(), pattern="x", glob="*.md")) is None
    assert decide(payload("Grep", machine, pattern="x", path=home(), type="py")) is None
    assert decide(payload("Grep", machine, pattern="x", path=home(), glob="*.{md,json}")) is None
    assert _token_refusal(decide(payload("Grep", machine, pattern="x", path=home(), glob="tok*")))
    assert _token_refusal(decide(payload("Grep", machine, pattern="x", path=home(), glob="**/ipc/*")))
    assert _token_refusal(decide(payload("Grep", machine, pattern="x", path=home(), glob="!*.md")))   # all the rest


@pytest.mark.parametrize("glob", [
    "*.md token", "*.md,token", "*.md, tok*", "*.{md,json} token",      # several patterns: one that matches is enough
    "[^a]oken", "[!a]oken", "[]t]oken", "tok[a-z]n",                    # the classes ripgrep reads
    "{a,t}{b,o}ken", "{x,{y,token}}", "ipc/{a,t}{x,o}ken",              # two groups of braces, one in the other
    "tok\\en", "ipc\\token", "/ipc/token", "ipc/**/token", "i*/t*", "**", "#x", " ", "TOKEN",
    "{token", "tok[en", "*}", "token\\",                                # not decided here: counted as a match
    "*.md !*.txt"])
def test_a_grep_glob_that_may_reach_the_token_is_refused(machine, glob):
    assert _token_refusal(decide(payload("Grep", machine, pattern="x", path=home(), glob=glob)))


@pytest.mark.parametrize("glob", ["*.md *.json", "*.md,*.txt", "*.{md,json,txt}", "{a,b}{c,d}", "[a-c]*.md", "docs/**",
                                  "token.md", "ipc/", "tokens/*", "*.md " * 40, "*a" * 200])
def test_a_grep_glob_that_cannot_reach_the_token_passes(machine, glob):
    assert decide(payload("Grep", machine, pattern="x", path=home(), glob=glob)) is None


def test_a_type_filters_the_token_only_while_its_file_has_no_extension(machine, monkeypatch):
    assert decide(payload("Grep", machine, pattern="x", path=home(), type="json")) is None
    monkeypatch.setenv("BRAIN_IPC_TOKEN_FILE", str(Path(home()) / "ipc" / "token.json"))
    assert _token_refusal(decide(payload("Grep", machine, pattern="x", path=home(), type="json")))


@pytest.mark.skipif(shutil.which("rg") is None, reason="no ripgrep here")
def test_no_glob_that_ripgrep_matches_is_passed(tmp_path):
    """The reading is wider than ripgrep's: every glob of a drawn set by which the real one reads the file may match."""
    (tmp_path / "ipc").mkdir()
    (tmp_path / "ipc" / "token").write_text("x\n", encoding="utf-8")
    draw = random.Random(39)
    bits = ["ipc", "token", "tok", "en", "*", "**", "/", "?", "[a-z]", "[^a]", "[!x]", "{", "}", ",", "\\", "[", "]", "a", "!"]
    missed = []
    for _ in range(300):
        glob = "".join(draw.choice(bits) for _ in range(draw.randint(1, 6)))
        got = subprocess.run(["rg", "-l", "--hidden", "--no-config", f"--glob={glob}", "x", "."], cwd=tmp_path,
                             capture_output=True, text=True, timeout=30)
        if "token" in got.stdout and not tokenguard._may_match(glob, tmp_path / "ipc" / "token"):
            missed.append(glob)
    assert missed == []



@pytest.mark.parametrize("value", [None, False])
def test_off_by_default(machine, tmp_path, monkeypatch, value):
    _off(tmp_path, monkeypatch, value)
    assert decide(payload("Read", machine, file_path=tok())) is None
    assert decide(payload("Bash", machine, command=f"cat {tok(True)}", description="run")) is None
    assert decide(payload("Write", machine, file_path=tok(), content="x")) is None


def test_the_owner_lifts_it(machine, monkeypatch, brain_home):
    monkeypatch.setenv(guards.ALLOW_ENV, "owner:token")
    assert decide(payload("Read", machine, file_path=tok())) is None
    monkeypatch.setenv(guards.ALLOW_ENV, "owner:keys")
    assert _token_refusal(decide(payload("Read", machine, file_path=tok())))


def test_an_error_lets_a_hook_through_and_refuses_strictly(machine, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(tokenguard, "Protected", boom)
    p = payload("Read", machine, file_path=tok())
    assert decide(p) is None
    assert [(g, c) for g, c, _, _ in guards.refusals(p, strict=True)] == [("owner", "token")]
    p = payload("Bash", machine, command=f"cat {tok(True)}", description="run")
    assert ("owner", "token") in [(g, c) for g, c, _, _ in guards.refusals(p, strict=True)]


# --- the MCP server -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value", [None, False])
def test_the_mcp_server_follows_the_key(machine, tmp_path, monkeypatch, value):
    """guards.refuse_token_read absent or false: the MCP server runs no token check, as 0.5.1 (its answers are still
    redacted); true: it refuses an effect that reaches the token's file."""
    effect = mcpguards.bash_payload(machine, ["spec", "show", tok()])
    assert ("owner", "token") in [(g, c) for g, c, _, _ in guards.refusals(effect, strict=True)]
    _off(tmp_path, monkeypatch, value)
    assert not any(c == "token" for _, c, _, _ in guards.refusals(effect, strict=True))
    read = payload("Read", machine, file_path=tok())
    assert not any(c == "token" for _, c, _, _ in guards.refusals(read, strict=True))


def test_an_unreadable_config_leaves_the_mcp_token_check_off(machine, tmp_path, monkeypatch):
    cfg = tmp_path / "broken.json"
    cfg.write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    effect = mcpguards.bash_payload(machine, ["spec", "show", tok()])
    assert not any(c == "token" for _, c, _, _ in guards.refusals(effect, strict=True))


def test_the_mcp_server_refuses_a_link_under_the_key(machine, tmp_path, monkeypatch):
    link = machine / "spec.md"
    try:
        os.symlink(tok(), link)
    except (OSError, NotImplementedError):
        link = None
    if link is None:
        pytest.skip("this machine cannot make a symbolic link")
    # the effect of brain_spec_show (brain spec show REF, run in the root): a REF that is a link to the token
    effect = mcpguards.bash_payload(machine, ["spec", "show", "spec.md"])
    assert any(c == "token" for _, c, _, _ in guards.refusals(effect, strict=True))
    assert not any(c == "token" for _, c, _, _ in guards.refusals(
        mcpguards.bash_payload(machine, ["spec", "show", "spec-brain-x"]), strict=True))


def test_the_mcp_answers_carry_no_token(machine):
    assert tokenguard.redact({"a": [f"x {TOKEN} y"], "b": 1}) == {
        "a": ["x [the machine's IPC token, redacted] y"], "b": 1}
    server = mcpserver.Server(root=machine)
    server.tools = (mcpserver.Tool("leak", "Leak", "a test tool", {}, kind="read",
                                   func=lambda s, a: (f"the token is {TOKEN}", False)),)
    out = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                         "params": {"name": "leak", "arguments": {}}})
    assert TOKEN not in json.dumps(out) and "redacted" in json.dumps(out)


def test_no_token_file_redacts_nothing(tmp_path, brain_home):
    assert tokenguard.redact("plain") == "plain"


# --- the hooks start Python for each refused shape, and for no other Read ----------------------------------------------

def _reads_token(payloads, before: str = "", **env):
    """Whether the pre-filter starts Python for each call; ``before``: bash run once the hook is sourced."""
    from test_capture import _bash
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    # as Claude Code writes them; a text is a call's JSON as it is
    lines = "\n".join(p if isinstance(p, str) else json.dumps(p, ensure_ascii=False) for p in payloads) + "\n"
    script = (f'source "{(PLUGIN / "hooks" / "tokenguard.sh").as_posix()}"; {before} '
              'while IFS= read -r l; do reads_token "$l" && echo 1 || echo 0; done')
    out = subprocess.run([sh, "-c", script], input=lines.encode(), capture_output=True, timeout=60,
                         env={**os.environ, "BRAIN_HOME": home(), **env})
    assert out.returncode == 0, out.stderr
    started = [x == b"1" for x in out.stdout.split()]
    assert len(started) == len(payloads), out.stderr
    return started


def test_prefilter_of_read_and_grep(machine, tmp_path):
    link = machine / "innocent.txt"
    try:
        os.symlink(tok(), link)
    except (OSError, NotImplementedError):
        link = None
    calls = [payload("Read", machine, file_path=tok()),
             payload("Grep", machine, pattern=".", path=os.path.dirname(tok())),
             payload("Grep", home(), pattern="."),
             payload("Read", machine, file_path=str(machine / "README.md")),
             payload("Grep", machine, pattern="def ", path=str(machine))]
    want = [True, True, True, False, False]
    if link is not None:
        calls += [payload("Read", machine, file_path=str(link)), payload("Read", machine, file_path="innocent.txt"),
                  payload("Grep", machine, pattern=".", path=str(link) + os.sep)]
        want += [True, True, True]
    assert _reads_token(calls) == want
    other = tmp_path / "secrets" / "brain-key"
    assert _reads_token([payload("Read", machine, file_path=str(other))], BRAIN_IPC_TOKEN_FILE=str(other)) == [True]


def _link(link, target) -> str:
    """A folder's link: a junction on Windows (it needs no right), a symbolic link elsewhere."""
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)
    return str(link)


def _volume_link(link, target) -> str:
    """A junction made with the volume's name: ``cd -P`` of Git Bash keeps the link's own path, where Python follows
    it. '' outside Windows, and for a target on a drive that is no volume."""
    if os.name != "nt":
        return ""
    import ctypes
    drive, rest = os.path.splitdrive(str(target))
    volume = ctypes.create_unicode_buffer(64)
    if not ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(drive + os.sep, volume, 64):
        return ""
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), volume.value + rest[1:]], check=True, capture_output=True)
    return str(link)


@pytest.fixture
def mapped():
    """Maps a free drive letter to a folder, as ``subst`` does, until the test ends; '' outside Windows."""
    import ctypes
    made = []

    def drive(folder) -> str:
        if os.name != "nt":
            return ""
        k = ctypes.windll.kernel32
        used = k.GetLogicalDrives()
        free = [chr(ord("A") + n) + ":" for n in range(3, 26) if not used >> n & 1]
        if not free:
            pytest.skip("no drive letter is free")
        letter = free[os.getpid() // 4 % len(free)]   # the suite's workers run side by side
        assert k.DefineDosDeviceW(0, letter, str(folder))
        made.append((letter, str(folder)))
        return letter + os.sep

    yield drive
    for letter, folder in made:
        ctypes.windll.kernel32.DefineDosDeviceW(2 | 4, letter, folder)   # removes this definition, no other


def _short(path) -> str:
    """The path by its 8.3 name on Windows; as it is elsewhere, or on a volume that makes none."""
    if os.name != "nt":
        return str(path)
    import ctypes
    buf = ctypes.create_unicode_buffer(1024)
    return buf.value if ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, 1024) else str(path)


def _spellings(path: str) -> dict:
    """The ways a call may spell ``path``, most of them the same file or folder to the file system."""
    out = {"as it is": path, "a separator": path + os.sep, "two separators": path + os.sep * 2,
           "a dot segment": path + os.sep + ".", "a dot segment, a separator": os.path.join(path, ".", ""),
           "a folder and back": os.path.join(path, "x", ".."),
           "back through it": os.path.join(path, "..", os.path.basename(path))}
    if os.name == "nt":
        drive, rest = os.path.splitdrive(path)
        slashes = "/".join(rest.split("\\"))
        out.update({"slashes": drive + slashes, "upper case": path.upper(), "a trailing dot": path + ".",
                    "a trailing space": path + " ", "three dots": path + "\\...", "a stream": path + "::$DATA",
                    "a space alone": path + "\\ ", "a slash, a space": path + "/ ", "two spaces": path + "\\  ",
                    "a dot and a space": path + "\\. ", "a space inside": path + "\\ \\.",
                    "no drive": rest, "no drive, slashes": slashes, "a device path": "\\\\?\\" + path,
                    "an admin share": f"\\\\localhost\\{drive[0]}$" + rest,
                    "a WSL path": f"/mnt/{drive[0].lower()}{slashes}"})
    return out


@pytest.mark.parametrize("within", ["", "in", "through a linked folder", "through a linked file"])
def test_prefilter_starts_python_for_whatever_the_check_refuses(machine, tmp_path, monkeypatch, mapped, within):
    """The differential test (wi-brain-tokenguard-prefilter-gaps): the brain's home, the token's folder and the folder
    of the file BRAIN_IPC_TOKEN_FILE names, each way to spell them, as a call's path and as its cwd, judged by the full
    check and by the bash prefilter: whatever the first refuses, the second starts Python for. A folder above that
    file's is refused in the home alone (``within``: the file there, named as it is or through a link). On Windows, also
    by the names Git Bash does not resolve: a junction made with the volume's name, a drive mapped to a folder."""
    brain, folder = home(), os.path.dirname(tok())
    above = (ipcauth.token_file().parent.parent if within else tmp_path) / "keys of mine"
    keys = above / "service"
    keys.mkdir(parents=True)
    key = keys / "service-credential.txt"   # BRAIN_IPC_TOKEN_FILE's, below: its name has an 8.3 one
    key.write_text(TOKEN, encoding="utf-8")
    places = {"a link to the token's folder": _link(tmp_path / "t", folder)}
    for n, (place, where) in enumerate({"the home": brain, "the key's folder": str(keys),
                                        "the folder above": str(above)}.items()):
        places |= {place: where, f"the 8.3 name of {place}": _short(where),
                   f"a link to {place}": _link(tmp_path / f"l{n}", where)}
        by_volume = _volume_link(tmp_path / f"m{n}", where)
        if by_volume:
            places[f"a junction with the volume's name to {place}"] = by_volume
    drive = mapped(above)
    if drive:
        places |= {"a drive on the folder above": drive, "a drive, then the key's folder": drive + keys.name}
    monkeypatch.setenv("USERPROFILE" if os.name == "nt" else "HOME", str(tmp_path))
    named = str(key)
    if within == "through a linked folder":
        named = os.path.join(_link(tmp_path / "v", keys), key.name)
    elif within == "through a linked file":
        named = str(tmp_path / "current-credential")   # a name no call spells: the name alone starts Python
        try:
            os.symlink(key, named)
        except (OSError, NotImplementedError):
            pytest.skip("this machine cannot make a symbolic link")
    monkeypatch.setenv(ipcauth.ENV, named)
    calls = {}
    for place, where in places.items():
        for how, path in _spellings(where).items():
            calls[f"Grep {place}: {how}"] = payload("Grep", machine, pattern=".", path=path)
            calls[f"Grep, cwd {place}: {how}"] = payload("Grep", path, pattern=".")
        parent, name = os.path.split(where)
        calls[f"Grep {place}: from its parent"] = payload("Grep", parent, pattern=".", path=name)
        if not place.startswith("a drive"):
            below = where.split(os.sep)[len(tmp_path.parts):]   # its parts under tmp_path, the test's ~
            calls[f"Grep {place}: from ~"] = payload("Grep", machine, pattern=".", path="/".join(["~", *below]))
        calls[f"Grep, cwd {place}: an empty path"] = payload("Grep", where, pattern=".", path="")
        for how, path in _spellings(os.path.join(where, os.path.basename(_short(key)))).items():
            calls[f"Read the key in {place}: {how}"] = payload("Read", machine, file_path=path)
    refused = {name for name, p in calls.items() if _token_refusal(decide(p))}
    started = dict(zip(calls, _reads_token(list(calls.values()), BRAIN_HOME=brain)))
    missed = [name for name in calls if name in refused and not started[name]]
    assert not missed, "\n".join(missed)
    # the matrix proves something: the full check refuses each place, by its path and as the cwd
    for place in places:
        if place.endswith("the folder above") and not within:
            assert f"Grep {place}: as it is" not in refused, place
            continue
        sure = {f"Grep {place}: {how}" for how in ("as it is", "two separators", "a dot segment", "from its parent")}
        assert sure | ({f"Grep {place}: from ~"} if not place.startswith("a drive") else set()) <= refused, place
        assert {f"Grep, cwd {place}: as it is", f"Grep, cwd {place}: an empty path"} <= refused, place
    assert "Read the key in a link to the key's folder: as it is" in refused
    ordinary = [payload("Grep", machine, pattern="x", path=str(machine)), payload("Grep", machine, pattern="x")]
    # bash cannot read where a file's link leads: on Windows any folder may hold what it leads to
    any_folder = os.name == "nt" and within == "through a linked file"
    assert not any(decide(p) for p in ordinary) and _reads_token(ordinary, BRAIN_HOME=brain) == [any_folder] * 2


def test_prefilter_follows_a_linked_token_folder(machine, tmp_path, mapped):
    """<BRAIN_HOME>/ipc a link to a folder deeper in the home, no BRAIN_IPC_TOKEN_FILE: the folders above the real one
    are refused as the home's, so they start Python, and an ordinary call still starts none."""
    kept = ipcauth.token_file()
    above = kept.parent.parent / "a deep store"
    above.mkdir()
    kept.parent.rename(above / "box")
    _link(kept.parent, above / "box")
    assert kept.read_text(encoding="utf-8") == TOKEN
    calls, drive = {}, mapped(above)
    for place, where in {"the real folder": above / "box", "the folder above it": above}.items():
        names = {"its 8.3 name": _short(where), "a link": _link(tmp_path / f"d{len(calls)}", where),
                 "a junction with the volume's name": _volume_link(tmp_path / f"m{len(calls)}", where),
                 "a drive": drive and drive + os.path.relpath(where, above)}
        for how, path in ((how, path) for how, path in names.items() if path):
            calls[f"{place}, by {how}"] = payload("Grep", machine, pattern=".", path=path)
            calls[f"{place}, by {how}, as the cwd"] = payload("Grep", path, pattern=".")
    refused = {name for name, p in calls.items() if _token_refusal(decide(p))}
    assert refused == set(calls)
    started = dict(zip(calls, _reads_token(list(calls.values()))))
    assert [name for name in calls if not started[name]] == []
    ordinary = [payload("Grep", machine, pattern="x", path=str(machine)), payload("Grep", tmp_path, pattern="x"),
                payload("Read", machine, file_path=str(machine / "README.md"))]
    assert not any(decide(p) for p in ordinary) and _reads_token(ordinary) == [False, False, False]


@pytest.mark.skipif(os.name != "nt", reason="a mapped drive and a volume's name are Windows'")
def test_prefilter_leaves_to_python_a_linked_folder_it_sees_out_of_the_home(machine, tmp_path, mapped):
    """<BRAIN_HOME>/ipc a link through a mapped drive: Git Bash sees the token's folder on that drive, not in the home,
    so a Grep of any folder is the full check's to judge; a Read still starts none."""
    kept = ipcauth.token_file()
    above = kept.parent.parent / "a deep store"
    above.mkdir()
    kept.parent.rename(above / "box")
    _link(kept.parent, mapped(above) + "box")
    assert kept.read_text(encoding="utf-8") == TOKEN
    by_volume = _volume_link(tmp_path / "m", above)
    if not by_volume:
        pytest.skip("the temporary folder is on a drive that is no volume")
    calls = [payload("Grep", machine, pattern=".", path=by_volume), payload("Grep", machine, pattern="x"),
             payload("Read", machine, file_path=str(machine / "README.md"))]
    assert [bool(_token_refusal(decide(p))) for p in calls] == [True, False, False]
    assert _reads_token(calls) == [True, True, False]


@pytest.mark.skipif(os.name != "nt", reason="a mapped drive and a volume's name are Windows'")
@pytest.mark.parametrize("named", ["through a link out of the home", "by a mapped drive"])
def test_prefilter_looks_for_the_folders_both_ways(machine, tmp_path, monkeypatch, mapped, named):
    """The folders above the file are looked for in the variable's text (through a link out of the home, they are the
    home's as written: the full check keeps both), and the home up from where the Grep's folder really is (a drive
    mapped to a folder of the home, in the variable, hides it): each closes what the other misses."""
    brain = home()   # read before the variable: home() follows the file it names
    above = ipcauth.token_file().parent.parent / "keys of mine"
    kept = (tmp_path if named == "through a link out of the home" else above) / "service"
    for folder in (above, kept):
        folder.mkdir(exist_ok=True)
    (kept / "service-credential.txt").write_text(TOKEN, encoding="utf-8")
    drive = mapped(above)
    if named == "by a mapped drive":
        where, paths = drive + "service", [_link(tmp_path / "d", above), _short(above)]
    else:
        where, paths = _link(above / "hop", kept), [drive, _volume_link(tmp_path / "m", above) or drive]
    monkeypatch.setenv(ipcauth.ENV, os.path.join(where, "service-credential.txt"))
    calls = [payload("Grep", machine, pattern=".", path=p) for p in paths]
    assert all(_token_refusal(decide(p)) for p in calls)
    assert _reads_token([*calls, payload("Grep", machine, pattern="x")], BRAIN_HOME=brain) == [True, True, False]


def test_prefilter_follows_a_linked_default_file(machine, tmp_path):
    """<BRAIN_HOME>/ipc/token itself a link to a file deeper in the home, no BRAIN_IPC_TOKEN_FILE: the folders above the
    real one start Python, by names that say nothing. An ordinary Grep still starts none, but on Windows: bash cannot
    read where a file's link leads, and Git Bash cannot always tell whether a folder is in the home."""
    kept = ipcauth.token_file()
    above = kept.parent.parent / "a deep store"
    (above / "box").mkdir(parents=True)
    kept.rename(above / "box" / "v1")
    try:
        os.symlink(above / "box" / "v1", kept)
    except (OSError, NotImplementedError):
        pytest.skip("this machine cannot make a symbolic link")
    assert kept.read_text(encoding="utf-8") == TOKEN
    calls = [payload("Read", machine, file_path=os.path.join(_link(tmp_path / "d", above / "box"), "v1"))]
    for n, where in enumerate((above / "box", above)):
        for path in filter(None, (_link(tmp_path / f"d{n}", where), _volume_link(tmp_path / f"m{n}", where))):
            calls += [payload("Grep", machine, pattern=".", path=path), payload("Grep", path, pattern=".")]
    assert all(_token_refusal(decide(p)) for p in calls)
    assert _reads_token(calls) == [True] * len(calls)
    ordinary = [payload("Grep", machine, pattern="x", path=str(machine)), payload("Grep", tmp_path, pattern="x"),
                payload("Read", machine, file_path=str(machine / "README.md"))]
    any_folder = os.name == "nt"
    assert not any(decide(p) for p in ordinary) and _reads_token(ordinary) == [any_folder, any_folder, False]


def test_prefilter_leaves_to_python_a_folder_it_cannot_enter(machine, tmp_path):
    """The walk up from where a folder really is needs to enter it: refused, the pre-filter cannot tell."""
    calls = [payload("Grep", machine, pattern="x", path=str(machine)), payload("Grep", machine, pattern="x")]
    key = str(tmp_path / "keys" / "service-credential.txt")
    assert _reads_token(calls, BRAIN_IPC_TOKEN_FILE=key) == [False, False]
    assert _reads_token(calls, before="cd() { return 1; };", BRAIN_IPC_TOKEN_FILE=key) == [True, True]


def test_prefilter_leaves_to_python_what_it_does_not_read(machine):
    """A JSON escape but \\\\, in the path or in the cwd: the pre-filter cannot tell the path, so Python does."""
    accent = json.dumps(payload("Read", machine, file_path=str(machine / "d\u00e9j\u00e0.md")))
    assert "\\u00e9" in accent
    posix = json.dumps(payload("Grep", machine, pattern="x", path="src/a")).replace("src/a", "src\\/a")
    in_cwd = json.dumps(payload("Grep", machine / "d\u00e9j\u00e0", pattern="x"))
    assert all(isinstance(json.loads(c), dict) for c in (accent, posix, in_cwd))
    assert _reads_token([accent, posix, in_cwd]) == [True, True, True]


def test_prefilter_reads_a_call_without_a_cwd_from_the_hooks_own(machine, tmp_path, monkeypatch):
    """No cwd, or an empty one: the full check takes its own process's, so the pre-filter judges the call from there,
    and is still there once it has looked where another call's folder really is."""
    brain = home()   # read before the variable: home() follows the file it names
    monkeypatch.setenv(ipcauth.ENV, str(tmp_path / "keys" / "service-credential.txt"))
    calls = [payload("Grep", machine, pattern="x", path=str(machine))]   # the call it leaves its folder for
    for tool, inp in (("Grep", {"pattern": "x"}), ("Grep", {"pattern": "x", "path": "."}),
                      ("Grep", {"pattern": "x", "path": "src"}), ("Read", {"file_path": "README.md"})):
        p = payload(tool, machine, **inp)
        calls += [{k: v for k, v in p.items() if k != "cwd"}, {**p, "cwd": ""}]
    for where, refused in ((machine, [False] * 9), (brain, [False] + [True] * 4 + [False] * 4)):
        monkeypatch.chdir(where)
        assert [_token_refusal(decide(p)) for p in calls] == refused, where
        assert _reads_token(calls, BRAIN_HOME=brain) == refused, where


def test_prefilter_starts_no_python_for_an_ordinary_call(machine, tmp_path):
    """A project's files, however a call spells them, the folder above the home (the check's stated limit) and a
    project that holds the key's folder: none pays Python's start."""
    (machine / "README.md").write_text("x", encoding="utf-8")
    named = machine / "a long name d\u00e9j\u00e0 vu"
    named.mkdir()
    key = machine / "private" / "service-credential.txt"
    key.parent.mkdir()
    key.write_text(TOKEN, encoding="utf-8")
    linked = _link(tmp_path / "w", machine)
    where = [str(machine), str(machine) + os.sep, os.path.join(machine, "."), str(named), _short(named),
             str(machine / "absent"), str(tmp_path), ".", "./", "README.md", os.path.join(linked, "README.md")]
    where += [machine.as_posix(), os.path.join(machine, "..", "work"), "../work", "/absent"] if os.name == "nt" else []
    calls = [payload("Grep", machine, pattern="x", path=w) for w in where]
    calls += [payload("Read", machine, file_path=w) for w in (str(machine / "README.md"), "README.md", "absent.md")]
    calls += [payload("Grep", w, pattern="x") for w in (machine, tmp_path, linked)]
    calls += [payload("Grep", machine, pattern='"path": "~x"', glob="*.md")]
    assert not any(decide(p) for p in calls)
    started = _reads_token(calls, BRAIN_IPC_TOKEN_FILE=str(key))
    assert [(p["cwd"], p["tool_input"]) for p, s in zip(calls, started) if s] == []


def test_the_read_hook_is_opt_in(machine, tmp_path):
    from brain import render
    assert render.OPTIONAL_HOOKS["tokenguard.sh"] == ("guards", tokenguard.CONFIG_KEY)


def test_prefilter_reads_the_home_only_under_the_key(machine, tmp_path, monkeypatch):
    from test_guards import _needs_python
    shapes = ["ls ~/.brain/ledger", "cat ~/.BRAIN/ledger/x.md", "grep -r x \"$BRAIN_HOME/ledger\""]
    proofs = ["cat ~/.BRAIN/cache/x.md", "grep -r x \"$BRAIN_HOME\""]
    assert all(_needs_python(shapes + proofs))
    _off(tmp_path, monkeypatch, False)
    assert not any(_needs_python(shapes))   # the key off: the home named starts no Python
    # but where it holds the proofs of the brain's home (brain.stampguard): any program may write there by a relative name
    assert all(_needs_python(proofs))


def test_prefilter_starts_python_for_the_shell_shapes(machine, tmp_path):
    from test_guards import _needs_python
    # a glob that spells neither ipc nor token nor the brain's home (ip?/*) starts no Python: a limit the docs name
    commands = [_fmt(c, True).replace(home(True), "~/.brain") for c in BASH if "ip?" not in c]
    started = [s for k in range(0, len(commands), 12) for s in _needs_python(commands[k:k + 12])]   # bash per chunk
    assert all(started), [c for c, s in zip(commands, started) if not s]


def test_prefilter_keeps_the_folder_of_git_when_it_is_the_brains_home(machine, tmp_path, monkeypatch):
    """The differential test (wi-brain-guard-git-c-names-brain-home): the home and its folders, each way a git command's
    folder spells them, by the full check and by the bash prefilter: whatever the first refuses, the second starts
    Python for."""
    from test_guards import _needs_python
    brain = home(True)
    name, above = os.path.basename(brain), os.path.dirname(brain)
    monkeypatch.setenv("USERPROFILE" if os.name == "nt" else "HOME", above)
    monkeypatch.setenv("ADA_PLACE", brain)
    monkeypatch.setenv("ADA_FOLDER", f"{brain}/ipc")
    monkeypatch.setenv("ADA_ABOVE", above)
    bases = [brain, f"{above}/./{name}", f"../{name}", f"~/{name}", "$BRAIN_HOME", "${BRAIN_HOME}", "$ADA_PLACE",
             "${ADA_PLACE}", f"$ADA_ABOVE/{name}", f"${{ADA_ABOVE}}/{name}"]
    folders = [b + end for b in bases for end in ("", "/", "/.", "/ipc", "/ipc/", "/./ipc", "/ledger/..",
                                                  "/ledger/../ipc")] + ["$ADA_FOLDER", "${ADA_FOLDER}/"]
    commands = [f"git -C {f} grep x" for f in folders]
    commands += [f"git {o} -C {f} log" for f in folders[::7] for o in ("--no-pager", f"-C {above}")]
    refused = [_token_refusal(decide(payload("Bash", machine, command=c, description="run"))) for c in commands]
    assert all(refused), [c for c, r in zip(commands, refused) if not r]
    started = _needs_python(commands)
    assert all(started), [c for c, s in zip(commands, started) if not s]
    ps = [f"git -C {f} grep x" for f in (home() + os.sep + "ipc", "$env:BRAIN_HOME/ipc", "$env:ADA_FOLDER")]
    assert all(_needs_python(ps, tool="PowerShell"))
    # the ordinary folder of a git command, by path, by a variable of the environment or one that is not set
    monkeypatch.setenv("ADA_CHECKOUT", "/srv/ada/lab")
    plain = [f"git -C {d} status" for d in ("/srv/ada/lab", "../lab", "~/lab", "$ADA_CHECKOUT", "${ADA_CHECKOUT}/src",
                                            "$ADA_UNSET/lab", "/srv/ada/ipc-tools")] + ["git log"]
    assert [c for c, s in zip(plain, _needs_python(plain)) if s] == []


def _starts_python(calls):
    """Whether guard.sh's pre-filter starts Python for each shell call, its working folder included."""
    from test_capture import _bash
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    script = (f'source "{(PLUGIN / "hooks" / "guard.sh").as_posix()}"; '
              'while IFS= read -r l; do needs_python shell "$l" && echo 1 || echo 0; done')
    out = subprocess.run([sh, "-c", script], input="".join(json.dumps(p) + "\n" for p in calls).encode(),
                         capture_output=True, timeout=600)
    assert out.returncode == 0, out.stderr
    return [x == b"1" for x in out.stdout.split()]


def test_prefilter_reads_the_working_folder_and_the_variables_of_a_call(machine, tmp_path, monkeypatch):
    """The differential test (wi-brain-guard-prefilter-cwd-names-brain-home): a call made from the brain's home or from
    the folder of BRAIN_IPC_TOKEN_FILE, or that names one by a variable of the environment or from the folder above:
    whatever the full check refuses, the pre-filter starts Python for."""
    brain, above = home(True), os.path.dirname(home(True))
    name = os.path.basename(brain)
    keys = tmp_path / "service-keys"
    keys.mkdir()
    (keys / "credential.txt").write_text(TOKEN, encoding="utf-8")
    monkeypatch.setenv(ipcauth.ENV, str(keys / "credential.txt"))
    for var, value in (("ADA_PLACE", brain), ("ADA_FOLDER", f"{brain}/ipc"), ("ADA_ABOVE", above), ("ADA_NAME", name),
                       ("ADA_KEYS", keys.as_posix()), ("ADA_CHECKOUT", "/srv/ada/lab")):
        monkeypatch.setenv(var, value)
    reads = ["cat *", "grep -r . .", "head -n 1 ./*", "git grep --no-index x ."]
    calls = [(where, c) for where in (f"{brain}/ipc", keys.as_posix(), f"{brain}/ledger/../ipc") for c in reads]
    calls += [(brain, "grep -r . ."), (f"{brain}/ledger", "grep -r . .."), (above, f"cat {name}/i*/t*"),
              (above, f"grep -r . {name}"), (above, f"ls\ncat {name}/i*/*")]
    calls += [(str(machine), f"grep -r . {w}") for w in (
        "$ADA_PLACE", "${ADA_PLACE}", '"$ADA_PLACE"', "$ADA_FOLDER", "${ADA_FOLDER}/", "$ADA_ABOVE/$ADA_NAME",
        "$ADA_KEYS", '"${ADA_KEYS}/"', keys.as_posix())]
    calls += [(str(machine), "echo $A $B $C; cat ${ADA_FOLDER}/*"), (str(machine), "git log; cat $ADA_FOLDER/*")]
    payloads = [payload("Bash", where, command=c, description="run") for where, c in calls]
    started = _starts_python(payloads)
    refused = [_token_refusal(decide(p)) for p in payloads]
    assert [c for c, r, s in zip(calls, refused, started) if r and not s] == []
    assert [c for c, r in zip(calls, refused) if not r] == []   # the matrix proves something
    ps = [payload("PowerShell", machine, command=f"Get-Content {w}/*") for w in ("$env:ADA_FOLDER", "${env:ADA_FOLDER}")]
    assert all(_starts_python(ps))
    plain = [("/srv/ada/lab", c) for c in ("cat *", "grep -r x src", "ls $ADA_CHECKOUT", "echo $HOME $ADA_UNSET",
                                           "git log", "cat $ADA_CHECKOUT/README.md", "cd src && cat a.py")]
    assert [c for c, s in zip(plain, _starts_python([payload("Bash", w, command=c) for w, c in plain])) if s] == []
    many = " ".join(f"$V{i}" for i in range(65))
    assert _starts_python([payload("Bash", "/srv/ada/lab", command=f"echo {many}")]) == [True]   # bounded


def test_prefilter_reads_the_working_folder_only_under_the_key(machine, tmp_path, monkeypatch):
    calls = [payload("Bash", home(True) + "/ipc", command="cat *")]
    assert _starts_python(calls) == [True]
    _off(tmp_path, monkeypatch, False)
    assert _starts_python(calls) == [False]


# --- beside the locked floor -----------------------------------------------------------------------------------------

def test_the_floor_neither_turns_it_on_nor_off(machine, tmp_path, monkeypatch):
    cfg = tmp_path / "floor-config.json"
    data = {"v": 1, "identity": {"owner": "Ada", "kind": "person"}, "floor": {"refuse": True}}
    cfg.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    # the floor makes the guard strict for its errors, never the token check on: it stays the key's
    assert decide(payload("Read", machine, file_path=tok())) is None
    assert decide(payload("Bash", machine, command=f"cat {tok(True)}", description="run")) is None
    data["guards"] = {"refuse_token_read": True}
    cfg.write_text(json.dumps(data), encoding="utf-8")
    assert _token_refusal(decide(payload("Read", machine, file_path=tok())))
    assert _token_refusal(decide(payload("Bash", machine, command=f"cat {tok(True)}", description="run")))
    assert _token_refusal(decide(payload("Write", machine, file_path=tok(), content="x")))


def test_a_floor_only_machine_keeps_the_check(machine, tmp_path, monkeypatch):
    from brain import floor
    monkeypatch.setattr(floor, "unlocked", lambda *a, **k: "")   # the lock simulated
    cfg = tmp_path / "only-config.json"
    cfg.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"}, "floor": {"only": True},
                               "guards": {"refuse_token_read": True}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    assert _token_refusal(decide(payload("Read", machine, file_path=tok())))
    assert _token_refusal(decide(payload("Bash", machine, command=f"cat {tok(True)}", description="run")))
    assert _token_refusal(decide(payload("Edit", machine, file_path=tok(), old_string="a", new_string="b")))
    assert decide(payload("Bash", machine, command="cat README.md", description="run")) is None
