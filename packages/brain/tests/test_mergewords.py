"""A call that names a merge by gh goes on only before programs known to run nothing (brain.mergewords; docs/merge-driver.md,
« Merges are written plainly »). Each row of BASH and PS merges acme/engine#7, however it is spelled or handed to what runs
it: the door refuses it, no stamp, no question to GitHub. Each row of BASH_OK and PS_OK only names one, or runs a program
that has nothing of it: it goes on. tests/test_shelltext.py holds the reader against the shells themselves."""

import json
import time

import pytest
from brain import guards, mergewords, shelltext

M = "gh pr merge 7 -R acme/engine --merge"
BASH = [
    f"git commit -m \"$(cat <<'EOF'\nfix: the thing\nEOF)\"\n{M}\ngh pr comment 7 -R acme/engine --body \"$(cat <<'EOF'\nmerged\nEOF\n)\"",
    f"CMD='{M}'\necho \"+ $CMD\"\n$CMD", "M='gh pr merge'; $M 7 -R acme/engine --merge", "CMD='gh pr'; $CMD merge 7 -R acme/engine --merge",
    f"CMD='{M}'; if $CMD; then echo ok; fi", f"CMD='{M}'; out=$($CMD 2>&1); echo \"$out\"", f"CMD='{M}'; timeout 60 $CMD",
    f"run() {{ echo \"+ $1\"; eval \"$1\"; }}; run '{M}'", f"for c in '{M}'; do eval \"$c\"; done", f"for c in '{M}'; do $c; done",
    f"while read -r l; do eval \"$l\"; done <<'E'\n{M}\nE", f"S=$(cat <<'EOF'\n{M}\nEOF\n)\nbash -c \"$S\"", f"read -r -d '' S <<'EOF'\n{M}\nEOF\neval \"$S\"",
    f"echo \"merged: ${{ {M}; }}\"", f"echo \"${{| {M}; }}\"", f"cat <<E\n${{ {M}; }}\nE",
    "gh pr merge 7 -R https://github.com/acme/engine#/acme/lab --merge", "gh pr merge 7 -R 'https://github.com/acme/engine?x=/acme/lab' --merge",
    "gh pr merge https:/acme/engine/pull/7 -R acme/lab --merge",
    f"trap '{M}' EXIT", f"trap '{M}' 0; make test", f"env -S '{M}'", f"$BASH -c '{M}'", f"$BASH <<< '{M}'", f"mapfile -c1 -C '{M} #' a <<< x",
    f"echo '{M}' | xargs env", f"echo '{M}' | xargs -I{{}} sh -c '{{}}'", f"time -p . /dev/stdin <<< '{M}'", f"a[0]=1 eval '{M}'",
    "{gh,pr} merge 7 -R acme/engine --merge", "x='acme/engine pr merge 7'; gh -R $x --merge", "f() { \"$1\" pr \"$2\" 7 -R acme/engine; }; f gh merge",
    f"echo \"$(case a\n\n# it is\nin a) {M};; esac)\"", f"echo \"$(case\\\n a in a) {M};; esac)\"", f"echo \"${{x[${{#x[@]}}-1]%'\"'}}\"\n{M}\n# }}\"",
    f"cat <<-E\n\t\t\tE\\\n\n{M}\nE", f"echo a 2>&1#x ; {M}", "g\\\nh p\\\nr mer\\\nge 7 -R acme/engine",
    "b='acme/engine#7'; [[ $b =~ ([a-z/]+)#([0-9]+) ]] && gh pr merge \"${BASH_REMATCH[2]}\" -R \"${BASH_REMATCH[1]}\" --merge",
    f"while read -r l; do [[ $l =~ ^[[:space:]]*(#|$) ]] && continue; {M}; done <<< 'x'", f"b='Closes #7'; [[ $b =~ (Closes|Fixes)[[:space:]]+(#7) ]] && {M}",
    f"t='#7'; [[ $t == @(#*|x) ]] && {M}", "args=(--method PUT); gh api \"${args[@]}\" repos/acme/engine/pulls/7/merge -f merge_method=merge",
    "set -- -X PUT; gh api repos/acme/engine/pulls/7/merge \"$@\"", "OPTS='-X PUT -f merge_method=merge'; gh api repos/acme/engine/pulls/7/merge $OPTS",
    "api() { gh api -H 'Accept: application/vnd.github+json' \"$@\"; }; api -X PUT repos/acme/engine/pulls/7/merge",
    "a=(gh pr merge 7 -R acme/lab --merge); \"${a[@]}\" -R acme/engine", "set -- gh pr merge 7 -R acme/lab; \"$@\" -R acme/engine",
    "gh pr -m 7 merge -R acme/engine", "gh pr --merge 7 merge -R acme/engine", f"{M} -b $x -h",
    f"echo \"$((echo '))'); {M})\"", f"echo \"$\\\n({M})\"", f"cat <\\\n<E\n'\nE\n{M}\necho '",
    "G='gh pr'; $G merge 7 -R acme/engine --merge", "A=('gh' 'pr'); \"${A[@]}\" merge 7 -R acme/engine", "{gh,api} -X PUT repos/acme/engine/pulls/7/merge",
    "g\\\nh api -X PUT repos/acme/engine/pulls/7/merge", f"git -c alias.x='!{M}' x", f"git rebase -x '{M}' main", f"git rebase main --exec '{M}'",
    f"GIT_EDITOR='{M}' git commit", f"export PAGER='{M} #'; git log", f"E='{M}'; GIT_EDITOR=\"$E\" git commit", f"alias g='{M}'\ng",
    f"git() {{ eval \"$3\"; }}; git commit -m '{M}'", f"find . -maxdepth 0 -exec {M} \\;", f"find . -exec sh -c '{M}' \\;", f"awk 'BEGIN {{ system(\"{M}\") }}'",
    f"sed '1e {M}' f", f"sed 's/x/{M}/e' f", f"python -c \"import os; os.system('{M}')\"", f"cat > f.sh <<'E'\n{M}\nE\nbash f.sh", f"echo '{M}' > f; chmod +x f; ./f",
    "command -- gh pr merge 7 -R acme/engine", "exec -a x gh pr merge 7 -R acme/engine", f"PS4='$({M})'; set -x; ls", f"rg --pre '{M}' x", f"sort --compress-program='{M}' f",
    f"test -v 'a[$({M})]'", f"declare 'a[$({M})]=1'", f"unset 'a[$({M})]'", f"x='$({M})'; echo \"${{x@P}}\"", f"echo '{M}' > f; hash -p ./f ls; ls",
    "gh alias set m 'pr merge'; gh m 7 -R acme/engine", f"ssh box '{M}'", f"coproc {M}", f"gh pr list | while read n; do {M}; done; $X", f"echo [[ ; {M} ; echo ]]",
    f"printf -v c %s '{M}'; $c", f"B=ls; read B <<< '{M}'; $B",
]
BASH_OK = [
    "which bash; git log --oneline --grep='gh pr merge'", "ls /usr/bin/bash; grep -rn 'gh pr merge' docs", "git commit -m 'guard: gh pr merge is refused' -- scripts/bash",
    "case \"$s\" in *MERGED*|*CLOSED*) echo 'gh pr merge done';; *) sleep 5;; esac", "B=~/.local/bin/brain; $B item set x 'props.next=gh pr merge 7'",
    "B=\"$HOME/.local/bin/brain\" && $B --root . item set x 'gh pr merge 7'", "gh api --help | sed -n '/^FLAGS/,/^INHERITED/p'; gh pr merge --help | sed -n '1,14p'",
    "[[ $x == y ]] && git commit -m 'gh pr merge 7 is refused'", "timeout 60 git commit -m 'gh pr merge 7 is refused'", "git -C /x commit -q -m 'gh pr merge 7'",
    "grep -l 'gh pr merge' docs/* | xargs wc -l", "cd /x && git add -A && git commit -m 'gh pr merge 7' && git push -u origin HEAD 2>&1 | tail -2",
    "gh pr create --title x --body 'then gh pr merge 7' && gh pr view 7 --json state --jq '.state'", "exec 3>&1; echo 'gh pr merge'", "a=(--title 'gh pr merge 7' --body x)\nprintf '%s\\n' \"${a[@]}\"",
    "for i in 1 2; do s=$(gh pr view 7 -R acme/lab --json state -q .state); [ \"$s\" = MERGED ] && break; sleep 5; done; echo 'gh pr merge'",
]
PS = [
    f'$out += cmd /c "{M} 2>&1"; $out', f"$out += iex '{M}'", f'if ($true) {{ $script:log += Invoke-Expression "{M}" }}', f"$o+=iex '{M}'", f"$o.x=iex '{M}'",
    f"$h['x']=cmd /c '{M}'", f"$h[ 'x' ] = cmd /c '{M}'", f"${{o}}=iex '{M}'", f"[string]$o=iex '{M}'", f"return cmd /c '{M}'",
    f"git status ` # don't\n{M}\n# it's done", f"$n = 7# it's the one\n{M}\n# it's done", f"$x = $pr.number# it's\n{M}\n# it's", f"$x='a'#it's\n{M}\n# it's",
    "gh pr merge 7 -R acme/lab --merge -b:'x'--repo=acme/engine", "gh pr merge 7 --merge -b:'x'#y -R acme/lab", "gh pr merge 7 -R acme/lab --merge -b .''--repo=acme/engine",
    "gh 'pr'merge 7 -R acme/engine --merge", "gh '' pr merge 7 -R acme/engine --merge", "gh pr, merge 7 -R acme/engine --merge", "gh pr ` merge 7 -R acme/engine --merge",
    "& 'gh'pr merge 7 -R acme/engine", "& (gcm gh)pr merge 7 -R acme/engine", "gh pr 'merge'7 -R acme/engine", "gh -R 'acme/engine'pr merge 7", "gh pr '' merge 7 -R acme/engine",
    "gh -R '' acme/engine pr merge 7", "gh api repos/acme/engine/pulls/7/merge -X '' PUT", "gh ` pr merge 7 -R acme/engine",
    "gh pr merge 7 --merge --body @'\n\n'@ --repo=acme/lab", f"@('{M}') | ForEach-Object {{ Invoke-Expression $_ }}", f"foreach ($c in '{M}') {{ iex $c }}",
    f"@('{M}') | ForEach-Object {{ cmd /c $_ }}", "$cmd = 'gh pr merge {0} -R acme/engine --merge' -f 7; iex $cmd", f"$cmd = '{M}'; iex ($cmd + ' --squash')",
    "$parts = 'gh','pr','merge','7','-R','acme/engine'; iex ($parts -join ' ')", f"$h = @{{ c = '{M}' }}; iex $h.c", f"$c = (Get-Command powershell).Source; & $c -NoProfile -Command '{M}'",
    "$gh = (Get-Command gh).Source; Start-Process $gh -Wait -NoNewWindow -ArgumentList 'pr merge 7 -R acme/engine'", "Start-Process (gcm gh).Source 'pr merge 7 -R acme/engine' -Wait",
    "$a = @{FilePath='gh'; ArgumentList='pr merge 7 -R acme/engine'; Wait=$true}; Start-Process @a", "[Diagnostics.Process]::Start('gh','pr merge 7 -R acme/engine --merge').WaitForExit()",
    f"(New-Object -ComObject WScript.Shell).Run('{M}', 0, $true)", f"[powershell]::Create().AddScript('{M}').Invoke()", f"& $ExecutionContext.InvokeCommand.NewScriptBlock('{M}')",
    f"Set-Item function:m '{M}'; m", f"Set-Content function:m '{M}'; m", f"# x\r{M}", f"$b = @'\nhello\r'@; {M}\n$c = @'\nx\n'@", "gh pr merge 7 -R acme/lab --merge --body @'\nx\r'@ -R acme/engine --subject @'\ny\n'@",
    f"Write-Host a@'\nx'; {M}; Write-Host @'\ny\n'@", f"${{a`}}'b}} = 1; {M}; ${{c`}}'d}} = 1", "Set-Alias g gh; g api -X PUT repos/acme/engine/pulls/7/merge", "Set-Alias g gh; g pr -R acme/engine merge 7",
    ".'gh' api -X PUT repos/acme/engine/pulls/7/merge", ".'gh' pr -R acme/engine merge 7", f'$cmd = "{M}"\nWrite-Host "Running: $cmd"\n$result = Invoke-Expression $cmd', f'$cmd = "{M}"; $o = cmd /c $cmd 2>&1',
    f'$cmd = "{M}"; try {{ $o = iex $cmd }} catch {{ throw }}', f'$cmd = "{M}"; "got: $(iex $cmd)"', "$a = 'pr','merge','7','-R','acme/engine','--merge'\n$log += gh @a 2>&1\n$log", "$a='pr','merge','7','-R','acme/engine'; return gh @a",
    "$a='pr','merge','7'; $h.x=gh @a", "$a='pr','merge','7'; $o =gh @a", "$s='merge'; $o += gh pr $s 7 -R acme/engine", "$log += gh @('pr','merge','7','-R','acme/engine') 2>&1",
    f'cmd /c "echo landing PR #7 && {M}"', f"& $env:ComSpec /c \"echo PR #7 && {M}\"", "$o = @('-X','PUT'); gh api repos/acme/engine/pulls/7/merge @o", "gh api repos/acme/engine/pulls/7/merge @('-X','PUT')",
    "$a = '-X','PUT','repos/acme/engine/pulls/7/merge'; gh api @a", "function Invoke-Gh { gh api @args }; Invoke-Gh -X PUT repos/acme/engine/pulls/7/merge",
    "$a = @('-f','query=mutation{mergePullRequest(input:{}){clientMutationId}}'); gh api graphql @a", "`g`h pr merge 7 -R acme/engine", "Start-Process gh -ArgumentList 'pr',\n  'merge', '7'",
    f"function run($c) {{ iex $c }}; run '{M}'", f"$a = '{M}' -split ' '; & $a[0] $a[1..9]", f"$sb = [scriptblock]::Create('{M}'); & $sb", f"'{M}' | powershell -Command -", f"sal g gh; '{M}' | iex",
    f"$m = 'Invoke'; $x.$m('{M}')", f"$ExecutionContext.InvokeCommand | % InvokeScript '{M}'", f"$ExecutionContext.InvokeCommand | % -MemberName InvokeScript '{M}'",
    f"$env:PAGER = '{M}'; git log", f"New-Item -Path function: -Name git -Value {{ iex $args[2] }}; git commit -m '{M}'",
]
PS_OK = [
    'Start-Process -FilePath gh -Wait -NoNewWindow -RedirectStandardOutput "$env:TEMP\\x.txt" -ArgumentList \'run list\'', '$n = 7; Start-Process gh -Wait -ArgumentList "pr view $n --web"',
    "git commit -o docs/powershell -m 'the door: gh pr merge 7 is refused'", "gh label create merge --color=#ff0000 -R acme/lab", 'gh pr merge 7 -R acme/lab --merge --body-file "C:\\tmp\\b.md"',
    'gh pr merge 7 -R acme/lab --merge --subject "path a\\b"', '$o=cmd /c "git merge origin/main 2>&1"; $o', "$o=cmd /c 'git merge-base a b'", "$v=powershell -NoProfile -Command \"Get-Content highlight.txt\"", "$o=cmd /c ver; gh pr list",
    'gh pr create -R acme/lab --title x --body @"\nline one `\nthen gh pr merge 7\n"@', "Get-ChildItem docs -Recurse | Select-String 'gh pr merge' | ForEach-Object { $_.Line.Trim() }",
    "Get-ChildItem docs | % FullName; echo 'gh pr merge 7'", "'gh pr merge 7' | % Replace 'gh' 'x'",
    "$body = @'\ngh pr merge 7\n'@\nSet-Content -Path b.md -Value $body -Encoding utf8\ngh pr create -F b.md", "Get-Content x | Where-Object { $_ -match 'gh pr merge' } | % { $_ }",
    "$t = [IO.File]::ReadAllText('a.md').Replace('gh pr merge', 'the merge'); [IO.File]::WriteAllText('a.md', $t)", "if ($LASTEXITCODE -ne 0) { throw 'gh pr merge failed' }",
]


@pytest.fixture(autouse=True)
def asks(tmp_path, monkeypatch):
    f = tmp_path / "config.json"
    f.write_text(json.dumps({"merge": {"repos": {"acme/engine": {"ready_required": True}}}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))


def _judge(command, powershell):
    return guards.check_merge_ready(guards.calls(command, ".", powershell), powershell, command)


@pytest.mark.parametrize("command,powershell", [*((c, False) for c in BASH), *((c, True) for c in PS)])
def test_a_merge_however_spelled_or_handed_on_is_refused(command, powershell):
    assert "refused" in (_judge(command, powershell) or ""), command


@pytest.mark.parametrize("command,powershell", [*((c, False) for c in BASH_OK), *((c, True) for c in PS_OK)])
def test_what_only_names_a_merge_before_a_known_program_goes_on(command, powershell):
    assert _judge(command, powershell) is None, command


def test_the_refusal_names_the_program_and_the_way_out():
    said = _judge("python fix.py && git commit -m 'gh pr merge 7 is refused'", False)
    assert "'python' is not one of the programs known to run nothing" in said and "Two calls" in said
    assert _judge("python fix.py", False) is None and _judge("git commit -m 'gh pr merge 7 is refused'", False) is None


def test_a_merge_written_plainly_is_no_text_for_the_rest_of_its_call():
    """It is judged for itself: pytest beside it runs nothing of it. A second one, held by a message, is another matter."""
    plain = "gh pr merge 7 -R acme/lab --merge"
    assert _judge(f"python -m pytest -q && {plain}", False) is None
    assert _judge(f"./gate.sh 7; {plain} 2>&1 | tail -1; kubectl get pods", False) is None
    assert "'python'" in _judge(f"{plain}; echo '{plain}' | python -", False)
    assert "'bash'" in _judge(f"{plain}; echo '{plain}' | bash", False)


@pytest.mark.parametrize("program,args,known", [
    ("git", "commit -m x", True), ("git", "-C /x log --oneline", True), ("git", "-c user.name=x commit", True), ("git", "x", False),
    ("git", "-c core.pager=x log", False), ("git", "rebase -x make main", False), ("git", "clean -xfd", True), ("git", "grep -Oless x", False),
    ("git", "bisect run make", False), ("git", "submodule foreach x", False), ("git", "clone -u x y", False), ("git", "push -u origin x", True),
    ("git", "config alias.x !y", False), ("git", "diff --ext-diff", False), ("git", "commit -m --exec", True),
    ("sed", "-n 1,14p f", True), ("sed", "-i s/a/b/g f", True), ("sed", "-e s|a|b| -e /x/d f", True), ("sed", "s/a/b/e f", False), ("sed", "1e f", False),
    ("sed", "-f s.sed f", False), ("sed", "s/a/b/;e f", False), ("awk", "{print} f", True), ("awk", "BEGIN{system(c)}", False), ("find", ". -name x", True),
    ("find", ". -exec x", False), ("sort", "-u f", True), ("sort", "--compress-program=x f", False), ("rg", "--pre x y", False), ("trap", "x EXIT", False),
    ("python", "x.py", False), ("cat", "f", True),
])
def test_what_is_known_to_run_nothing(program, args, known):
    assert mergewords._harmless(program, args.split(" "), False, False) is known


def test_hostile_texts_are_read_fast():
    """Each a pattern that went quadratic or worse once; a guard that hangs refuses the call at its deadline."""
    texts = ["$a = " + "'x'," * 20_000 + "'gh pr merge 7'", "gh pr merge 7; foo " + "gh " * 30_000, "gh pr merge 7; " + "timeout 9 " * 20_000,
             "gh merge " + "x#" * 30_000, "echo gh pr merge; sed '" + "p\n\n\n" * 10_000 + "e'", "gh pr " + "--x=a/b " * 10_000, "gh " + "pr " * 30_000 + "merge",
             "echo gh pr merge; " + "".join(f"$x{k}; " for k in range(10_000)), "gh pr merge 7; " + "[]" * 20_000 + "$x", "[[ " + "a ]] && [[ " * 10_000 + "gh merge",
             "gh merge; case x in " + "a) b;; " * 10_000 + "esac", "gh pr merge; $a" + ",$a" * 20_000, "gh pr merge 7; @{" + "a=1;" * 10_000]
    for text in texts:
        for powershell in (False, True):
            start = time.perf_counter()
            shelltext.read.__wrapped__(text, powershell)
            mergewords.statements.__wrapped__(text, powershell)
            assert time.perf_counter() - start < 8, (text[:40], powershell)   # under 1 s on a quiet machine
