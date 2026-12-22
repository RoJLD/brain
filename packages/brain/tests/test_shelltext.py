"""What a shell runs in a call's text (brain.shelltext, brain.mergewords), held against the shells themselves: each text
is run by a real bash, or by Windows PowerShell where there is one, with a gh that only writes its arguments down. What
ran a merge is refused by the door of a merge; since 2026-12-22 what only named one is refused too, while a repo asks,
as a text that names a merge (the guard no longer reads which program may run it). No stamp, no network, no real gh."""

import json
import os
import shutil
import subprocess
import sys
import time

import pytest
from brain import guards, mergewords, shelltext

BASH = shutil.which("bash")
if os.name == "nt":   # not WSL's
    BASH = next((p for p in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe")
                 if os.path.isfile(p)), BASH)
POWERSHELL = shutil.which("powershell") if os.name == "nt" else None
M = "gh pr merge 7 -R acme/engine --merge"

# Each runs the merge, wherever it stands
BASH_RUNS = [
    "echo \"To land it: `" + M + "`\"", "git commit -m \"docs: `" + M + "` is refused\"",                         # H1
    "echo \"a `echo \\\"b \\`" + M + "\\`\\\"` c\"", "bash -c 'echo \"`" + M + "`\"'", "echo \"$(echo \"`" + M + "`\")\"",
    f"cat <<EOF\n$({M})\nEOF", f"cat > note.md <<EOF\nMerged: `{M}`\nEOF", f"cat <<-EOF\n\tit's $({M})\n\tEOF",     # M1
    f"cat <<EOF\nEOF \n  EOF\n$({M})\nEOF", f"cat <<EOF\nx\\\nEOF\n$({M})\nEOF", f"cat <<'A' <<B\nit's\nA\n$({M})\nB",
    f"cat <<E'OF' > f\nhello\nEOF\n{M}", f"cat <<EO\\F > f\nhello\nEOF\n{M}", f"cat <<\"E\"OF > f\nit's\nEOF\n{M}",   # M2
    f"n=1; echo $((1<<n))\n{M}", f"k=1; (( m = 1<<k ))\n{M}", f"a[1<<2]=3\n{M}", f"echo $[1<<2]\n{M}",
    f"cat <<-EOF\n\tit's\n\tEOF\n{M}; echo 'x'", f"cat <<EOF\n  EOF\nit's\nEOF\n{M}; echo 'x'",
    "g\\h pr merge 7 -R acme/engine", "g''h pr merge 7 -R acme/engine", "\"g\"h pr merge 7 -R acme/engine",          # M7
    "G=g; ${G}h pr merge 7 -R acme/engine", "{gh,pr,merge,7,-R,acme/engine}", "gh pr {merge,7} -R acme/engine",
    "$'\\x67h' pr $'\\x6derge' 7 -R acme/engine", "bash -c 'g\\h pr merge 7 -R acme/engine'",
    "for s in merge; do gh pr $s 7 -R acme/engine; done", "gh pr \"$(printf m%s erge)\" 7 -R acme/engine",
    "f() { gh pr \"$1\" 7 -R acme/engine; }; f merge", "set -- pr merge 7 -R acme/engine; gh \"$@\"",
    "printf '%s\\n' 'gh pr merge 7 -R acme/engine' | bash", "source <(echo gh pr merge 7 -R acme/engine)",
    "bash <<< 'gh pr \"$(printf m%s erge)\" 7 -R acme/engine'", "echo pr merge 7 -R acme/engine | xargs gh",
    "bash <<'E'\ncat <<-E\n\tit's\n\tE\ngh pr merge 7 -R acme/engine\nE",
    f"echo \"${{x:-$({M})}}\"", f"echo \"${{x:-`{M}`}}\"", f"x='\"'; echo \"${{x#'\"'}}\"; {M}; echo 'z'",
    f"echo \"$(( 1 + $({M} >&2; echo 1) ))\"", f"echo \"$(case a in a) {M};; esac)\"", f"cat <({M})",
    f"echo \\$'it'; {M}; echo 's'", f"# it's\n{M}", f"echo a#b\\'; {M}; echo \\'", f"echo `# don't\n{M}`",
    "gh pr mer\\\nge 7 -R acme/engine", "gh >&o pr merge 7 -R acme/engine", "gh>o pr merge 7 -R acme/engine",
    f"CMD='{M}'\necho \"+ $CMD\"\n$CMD", "M='gh pr merge'; $M 7 -R acme/engine", f"for c in '{M}'; do eval \"$c\"; done",            # handed on
    f"run() {{ echo \"+ $1\"; eval \"$1\"; }}; run '{M}'", f"trap '{M}' EXIT; exit", f"$BASH -c '{M}'", f"while read -r l; do $l; done <<< '{M}'",
    f"echo '{M}' > f; . ./f", f"a=({M}); \"${{a[@]}}\"", "{gh,pr} merge 7 -R acme/engine", "x='acme/engine'; G='gh pr'; $G merge 7 -R $x",
    f"[[ 'a#' =~ (a#|b) ]] && {M}", f"[[ 'a#7' =~ ([a-z]+)#([0-9]+) ]] && {M}", f"for l in x; do [[ $l =~ ^(#|$) ]] && continue; {M}; done",        # no comment
    f"cat <<-E\n\t\tE\\\n\n{M}\nE", f"echo a 2>&1#x ; {M}", f"echo \"$((echo '))'); {M})\"", f"case a in a|b) {M};; *) x;; esac",
]
# Each names it, and runs nothing
BASH_NAMES = [
    f"echo '{M}'", f"git commit -m 'docs: {M} is refused'", f"cat <<'EOF'\n$({M}) and `{M}`\nEOF",
    f"cat <<EOF\n{M}, \\$({M}) and \\`{M}\\`\nEOF", f"git commit -m \"$(cat <<'EOF'\nit's `{M}`\nEOF\n)\"",
    f"case '{M}' in x) echo a;; *) echo b;; esac", f"[[ '{M}' == x ]] || echo no", f"a=('{M}' x); echo \"${{#a[@]}}\"", f"B=grep; $B -c '{M}' /dev/null",
    f"echo '{M}' | sed -n '1,5p' | grep -c gh", f"exec 3>&1; echo '{M}'", f"echo \"say \\`{M}\\`\"", f"echo \"say \\$({M})\"", f": # `{M}`", f"grep -c '{M}' /dev/null", f"cat <<E'O'F\n`{M}`\nEOF",
    "x=1; echo \"${x#'\"'}\" 'gh pr merge 7'", f"echo $((1<<2)) '{M}'", f"echo $'it\\'s {M}'",
]
PS_RUNS = [
    f'Write-Host "Merged: $({M})"', f'$out = "$({M} 2>&1)"; $out', f'"$({M})"', f'Write-Host "a" "b $("c $({M})")"',    # H2
    f'$body = @"\n$({M})\n"@', f'$body = @"\nit\'s `$(x) $({M})\n"@', f"$b = @'\nit's \"\n'@\n{M}; 'x'",
    f"Write-Host \u201cit's\u201d; {M}; Write-Host 'x'", f"git commit -m \u201cthe door's text\u201d; {M}; echo 'done'",  # M3
    f"Write-Host \u201ea\u201c; {M}", f"Write-Host 'x'#it's\n{M}; 'y'", f"Write-Host a`'b; {M}; 'y'",                      # M4
    f"<# it's #> {M}; 'x'", f"${{it's}} = 1; {M}; 'x'", f"Write-Host a\r{M}", "g`h pr merge 7 -R acme/engine",
    "& ('g'+'h') pr merge 7 -R acme/engine", "$s = 'merge'; gh pr $s 7 -R acme/engine",
    "& ([scriptblock]::Create('gh pr merge 7 -R acme/engine'))", "'gh pr merge 7 -R acme/engine' | iex",
    "$a = 'pr','merge','7','-R','acme/engine'; gh @a", "gh pr ('mer'+'ge') 7 -R acme/engine",
    "$a = 'pr','merge','7','-R','acme/engine'; $log += gh @a 2>&1", "$a = 'pr','merge','7','-R','acme/engine'; & { return gh @a }",
    f"$cmd = '{M}'; $out = Invoke-Expression $cmd", f"$out += iex '{M}'", f"$h = @{{}}; $h['x'] = iex '{M}'", f"foreach ($c in '{M}') {{ iex $c }}",
    f"@('{M}') | ForEach-Object {{ Invoke-Expression $_ }}", f"function run($c) {{ iex $c }}; run '{M}'", f"$sb = [scriptblock]::Create('{M}'); & $sb",
    f"Write-Host x ` # don't\n{M}\n# it's", f"$n = 7# it's\n{M}\n# it's", f"$x='a'#it's\n{M}\n# it's", f"# x\r{M}", f"Write-Host a@'\nx'; {M}; Write-Host @'\ny\n'@",
    f"${{a`}}'b}} = 1; {M}; ${{c`}}'d}} = 1", f"$b = @\"\na `\nit's\n\"@\n{M}", "Set-Alias g gh; g pr merge 7 -R acme/engine",
]
PS_NAMES = [
    f"Write-Host '{M}'", f"git commit -m 'docs: {M} is refused'", f"$b = @'\n$({M}) and `{M}`\n'@", f'Write-Host "say `$({M})"',
    f"$b = '{M}'.Replace('gh', 'x')", f"'{M}' | Where-Object {{ $_ -match 'x' }}", f"$b = @\"\na `\n{M}\n\"@", f"# $({M})\n'x'", f"Write-Host \u2018it {M}\u2019", f"$b = @\"\n{M}, `$({M})\n\"@",
]


@pytest.fixture(autouse=True)
def asks(tmp_path, monkeypatch):
    f = tmp_path / "config.json"
    f.write_text(json.dumps({"merge": {"repos": {"acme/engine": {"ready_required": True}}}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))


def _judge(command, powershell=False):
    return guards.check_merge_ready(guards.calls(command, ".", powershell), powershell, command)


def _ran(tmp_path, commands, powershell):
    """Whether each of ``commands`` ran gh on the merge, under the real shell: one process, a log by command."""
    work, home = tmp_path / "work", tmp_path / "bin"
    work.mkdir()
    home.mkdir()
    for k, c in enumerate(commands):
        (tmp_path / f"{k}.txt").write_text(c, encoding="utf-8", newline="")
    logs = [tmp_path / f"{k}.log" for k in range(len(commands))]
    at, env = tmp_path.as_posix(), {**os.environ, "GH_TOKEN": "none"}
    if powershell:
        script = tmp_path / "run.ps1"
        script.write_text(
            f"function global:gh {{ Add-Content -LiteralPath $global:log -Value \"$args\" -Encoding UTF8 }}\n"
            f"function global:git {{ }}\nforeach ($k in 0..{len(commands) - 1}) {{\n  $global:log = \"{at}/$k.log\"\n"
            f"  $c = [IO.File]::ReadAllText(\"{at}/$k.txt\")\n"
            "  try { $null = (& ([scriptblock]::Create($c)) *>&1) } catch { }\n}\n", encoding="utf-8-sig")
        argv = [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    else:   # a script first on the PATH too, for xargs; the function reaches the nested shells by BASH_ENV
        (home / "gh").write_text('#!/usr/bin/env bash\necho "$*" >> "$GHLOG"\n', encoding="utf-8", newline="\n")
        (home / "gh").chmod(0o755)
        (tmp_path / "env.sh").write_text('gh() { echo "$*" >> "$GHLOG"; }\ngit() { :; }\n', encoding="utf-8", newline="\n")
        script = tmp_path / "run.sh"
        script.write_text(
            f'cd "$1" || exit 9\nPATH="$2:$PATH"\n. "$3/env.sh"\nfor k in $(seq 0 {len(commands) - 1}); do\n'
            '  ( export GHLOG="$3/$k.log"; IFS= read -r -d "" c < "$3/$k.txt"; eval "$c" ) > /dev/null 2>&1 < /dev/null\n'
            "done\n", encoding="utf-8", newline="\n")
        argv = [BASH, "--noprofile", "--norc", str(script), work.as_posix(), _unix(home), at]
        env["BASH_ENV"] = f"{at}/env.sh"
    r = subprocess.run(argv, cwd=work, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    assert r.returncode in (0, 1), r.stderr[-500:]
    return ["pr merge 7 -R acme/engine" in (f.read_text(encoding="utf-8-sig") if f.is_file() else "") for f in logs]


def _unix(p):
    """A PATH entry as Git Bash writes it."""
    s = p.as_posix()
    return f"/{s[0].lower()}{s[2:]}" if s[1:2] == ":" else s


@pytest.mark.skipif(not BASH, reason="no bash")
def test_what_bash_runs_or_only_names_is_refused(tmp_path):
    ran = _ran(tmp_path, BASH_RUNS + BASH_NAMES, False)
    for command, yes in zip(BASH_RUNS + BASH_NAMES, ran, strict=True):
        assert yes is (command in BASH_RUNS), f"bash says otherwise: {command!r}"
        assert _judge(command), command
    for command in BASH_NAMES:
        assert "refused" in _judge(command), command


@pytest.mark.skipif(not POWERSHELL, reason="no Windows PowerShell")
def test_what_powershell_runs_is_refused_and_what_it_only_names_goes_on(tmp_path):
    ran = _ran(tmp_path, PS_RUNS + PS_NAMES, True)
    for command, yes in zip(PS_RUNS + PS_NAMES, ran, strict=True):
        assert yes is (command in PS_RUNS), f"PowerShell says otherwise: {command!r}"


@pytest.mark.parametrize("command,names", [*((c, False) for c in PS_RUNS), *((c, True) for c in PS_NAMES)])
def test_powershells_texts_are_judged_so_on_any_machine(command, names):
    said = _judge(command, True)
    assert said, command
    assert not names or "names a merge by gh in a text" in said, (command, said)


@pytest.mark.skipif(not BASH, reason="no bash")
def test_a_merge_inside_two_of_them_is_refused_too(tmp_path):
    """Each way a text holds a merge put inside another: the reader reads the code of a string as it reads the call."""
    outer = ["echo \"a $({}) b\"", "cat <<OUT\nit's $({})\nOUT", "( {} )", "x=$({})", "if true; then {}\nfi", "echo \"${{y:-$({})}}\"",
             "f() {{ {}\n}}; f", "cat <({})"]
    commands = [o.format(c) for k, c in enumerate(BASH_RUNS) for o in (outer[k % 8], outer[(k + 3) % 8])]
    for command, yes in zip(commands, _ran(tmp_path, commands, False), strict=True):
        assert not yes or _judge(command), command


@pytest.mark.parametrize("command,powershell", [
    ("echo 'a", False), ('echo "a', False), ("echo `a", False), ("echo $(a", False), ("cat <<EOF\nx", False), ("cat <<$E\nx\n$E", False),
    ("echo \"${a", False), ("echo \"$(case a in a) x;; esac)\"", False), ("gh pr merge 7 \\\r\n", False), ("echo $'a", False),
    ("'a", True), ('"a', True), ("@'\na", True), ("<# a", True), ("$(a", True), ("a --% b", True), ("a\rb", True), ("(a)#it's", True),
    ("$(" * 40 + ")" * 40, False), ("$(" * 40 + ")" * 40, True),
])
def test_a_text_that_cannot_be_followed_says_so_and_is_refused_when_it_names_a_merge(command, powershell):
    assert not shelltext.read(command, powershell).sure
    assert _judge(f"{command}\n# {M}", powershell)
    if "gh" not in command:
        assert _judge(command, powershell) is None   # nothing of a merge in it


def test_the_mask_is_as_long_as_the_text_and_fast():
    texts = ["github " + "/" * 60_000, "gh " * 30_000 + "merge", "gh pr merge 7 " * 5_000, "gh pr merge 7; " * 5_000,
             "merge gh '" + "\\" * 60_000, 'merge gh "' + "$(" * 20_000, "merge gh " + "#x " * 30_000, "merge gh <<A\n" + "x\n" * 30_000,
             "merge gh " + "`" * 60_000, "merge gh @'\n" * 5_000, "merge gh " + "'\"" * 30_000, "", "merge gh",
             "merge gh " + '"$(' * 5_000, "gh pr merge " + "pr merge " * 10_000, "gh " + "api " * 30_000 + "merge", "gh merge " + "(" * 60_000,
             "gh merge " + "((" * 30_000, "gh merge " + "${" * 30_000, "gh merge " + "x\\\n" * 30_000, "gh merge <<A\n" + "x\\\n" * 30_000,
             "gh merge " + "<<A " * 5_000 + "\n" + "A\n" * 5_000, "gh merge " + "bash -c " * 5_000, "gh merge " + '"$x" ' * 20_000,
             "gh merge " + "$(x) " * 10_000, "gh merge " + "{a,b} " * 10_000, "gh merge " + "<(" * 20_000, "bash merge gh " + "'x y' " * 10_000,
             "merge gh " + "\u201c" * 30_000, "merge gh @\"\n" + "$(x)" * 10_000, "gh pr merge 7 " + "--body x " * 20_000 + "$y"]
    for text in texts:
        for powershell in (False, True):
            start = time.perf_counter()
            assert len(shelltext.read.__wrapped__(text, powershell).mask) == len(text), text[:20]
            mergewords.statements.__wrapped__(text, powershell)
            assert time.perf_counter() - start < 5, (text[:30], powershell)   # under 1 s on a quiet machine


def test_the_reader_imports_no_gate():
    """A brain where no repo asks pays for its config.json, not for the merge gate and all it reads."""
    code = ("import sys; from brain import guards; c = 'gh pr merge 7 -R acme/lab'; "
            "assert guards.check_merge_ready(guards.calls(c, '.'), False, c) is None; "
            "print(*[m for m in ('mergeready', 'review', 'public', 'sessions', 'usage') if 'brain.' + m in sys.modules])")
    before = "import sys; from brain import guards; print(*[m for m in ('mergeready', 'review', 'public', 'sessions', 'usage') " \
             "if 'brain.' + m in sys.modules])"
    cfg = os.environ["BRAIN_CONFIG"]
    with open(cfg, "w", encoding="utf-8") as f:
        f.write("{}")
    out = [subprocess.run([sys.executable, "-c", c], capture_output=True, text=True, env=os.environ.copy()) for c in (before, code)]
    assert all(r.returncode == 0 for r in out), out[1].stderr[-400:]
    assert out[0].stdout == out[1].stdout
