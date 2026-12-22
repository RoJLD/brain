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
    f"[ -n \"$DRY_RUN\" ] && RUN=echo\n$RUN {M}", f"if [ \"$1\" = --dry-run ]; then RUN=\"echo\"; fi; $RUN {M}", f"# RUN=echo to preview\n$RUN {M}",   # empty, after all
    f"printf 'set -e\\n{M}\\n' | bash", f"echo -e 'set -e\\n{M}' | bash", f"bash -c $'set -e\\n{M}'", f"printf '#!/bin/sh\\n{M}\\n' > land.sh && sh land.sh",
    f"printf 'x\\t{M}' | cut -f2 | sh", f"python - <<'EOF'\nopen('r.sh', 'w').write('set -e\\n{M}\\n')\nEOF\nbash r.sh", "echo 'gh pr merge\\n' | bash",
    f"brain timed --task x -- {M}", f"brain timed -- bash -c '{M}'", f"brain timed --shell -- '{M}'",
    "GH=$(which gh); [ -n \"$SKIP\" ] ||{ \"$GH\" pr merge 7 -R acme/engine; }", f"echo '{M}' > m.sh; [ -f m.sh ] &&{{ bash m.sh; }}", f"CMD='{M}'; true;{{ $CMD; }}",
    f"cat > ./test <<'EOF'\n{M}\nEOF\nchmod +x ./test && ./test", f"echo '{M}' > bin/brain; bin/brain", f"echo '{M}' > /tmp/join; /tmp/join",
    "cat > m.sh <<'EOF'\np=repos/acme/engine/pulls/$1\ngh api --method PUT $p/merge\nEOF\nbash m.sh 7", "cat > m.sh <<'EOF'\ngh api -X PUT \"repos/acme/engine/pulls/$(cat n)/merge\"\nEOF\nbash m.sh",
    "GH=\"timeout 60 gh pr\"; $GH view 7 -R acme/engine; $GH merge 7 -R acme/engine", "G=\"timeout 60 gh\"; a=merge; $G pr $a 7 -R acme/engine", f"a=(;; esac\n{M}", f"(RUN=echo); $RUN {M}", f"[ \"$CI\" ] && SUDO=echo; $SUDO {M}",
    "GH=$(which gh); [[ a == a ]] # it's open\n\"$GH\" pr merge 7 -R acme/engine\n# don't", f"[[ a == a ]]\n[[ \"fix #12\" =~ (#[0-9]+)$ ]] && {M}",
    "GH=$(which gh); (cd .; case \"$n\" in 1) echo a;; esac; \"$GH\" pr merge 7 -R acme/engine)", f"( case \"$x\" in a) echo a;; esac; {M} )",
    f"echo '{M}' > m.sh\n(case $n in [0-9]*) echo ok;; esac && bash m.sh) || exit 1", f"case $n in 7) ;; *) [[ '(#12)' =~ (#[0-9]+) ]] && {M};; esac", f"time [[ \"#12\" =~ (#[0-9]+) ]] && {M}",
    f"case a in (a) {M};; esac", f"case a in a) case b in b) {M};; esac;; esac", f"if [[ $t == (#*) ]]; then {M}; fi", f"echo (#a) ; {M}",
    "cat > m.sh <<'EOF'\ngh -R acme/engine pr \"$1\" 7\nEOF\nbash m.sh merge", "python - <<'EOF'\nfor a in ('ready', 'merge'):\n    run(f\"gh pr {a} 7 -R acme/engine\")\nEOF",
    "cat > land.sh <<'EOF'\nACTION=\"${2:-merge}\"\ngh pr \"$ACTION\" \"$1\" -R acme/engine\nEOF\nbash land.sh 7", "act=auto-merge; act=${act#auto-}; cat > l.sh <<E\ngh pr $act 7\nE\nbash l.sh",
    "python - <<'EOF'\nimport subprocess\nfor sub in ('ready', 'merge'):\n    subprocess.run(['gh', 'pr', sub, '7', '-R', 'acme/engine'])\nEOF",
    "python - <<'EOF'\nimport subprocess\ndef gh(*a):\n    subprocess.run(['gh', 'pr', *a, '-R', 'acme/engine'])\ngh('merge', '7')\nEOF",
    f"echo '1e {M}' | xargs sed", f"echo 'BEGIN{{system(\"{M}\")}}' | xargs awk", f"git config alias.x '!{M}' get", f"git config alias.x '!{M}' list", f"sed 's/a/b/' f -e '1e {M}'",
    f"brain --root . timed -- {M}", f"GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=alias.st GIT_CONFIG_VALUE_0='!{M}' git st",
    f"printf '[core]\\n  pager = {M}\\n' > d/.gitconfig; HOME=d git log", f"export GIT_CONFIG_GLOBAL=x; echo '{M}' > x; git log", f"LD_PRELOAD=./x.so git log; echo '{M}'",
    f"mkdir b; echo '{M}' > b/ls; chmod +x b/ls; PATH=b:$PATH ls", f"git rebase -ix '{M}' HEAD~1", f"git config alias.x '!{M}'", f"find . -exec {M} \\; -exec ls {{}} +", f"sed -n '1p;1e {M}' f", f"sed 'y/a/b/;s/x/{M.split('/')[0]}/e' f",
    f"printf -v c %s '{M}'; $c", f"B=ls; read B <<< '{M}'; $B",
    "python - <<'EOF'\nimport subprocess\nbase = [\"gh\", \"-R\", \"acme/engine\", \"pr\"]\nsubprocess.run(base + [\"merge\", \"7\", \"--merge\"])\nEOF",
    "perl -e 'my $s = \"merge\"; system(\"gh\", \"pr\", $s, \"7\", \"-R\", \"acme/engine\")'", "python -c \"import os; v='merge'; os.system('gh pr ' + v + ' 7')\"",
    f"B=~/bin/brain; read 'B' <<< '{M}'; $B", f"B=~/bin/brain; declare \"B={M}\"; $B", f"B=~/bin/brain\n# don't\nread B <<< '{M}'\n$B # it's",
    f"B=~/bin/brain; declare 'B[0]={M}'; $B", "B=gh; declare 'B+= pr merge 7 -R acme/engine'; $B",
    f"awk 'BEGIN{{x=4/2; system(\"{M}\"); y=1/2}}'", f"awk 'BEGIN{{x=4/2; print \"x\" | \"{M}\"; y=1/2}}'",
]
BASH_OK = [
    "npm test && git commit -m 'docs: install gh (the GitHub CLI) first'", "pytest -q && gh pr create --title 'x' --body 'Needs gh (2.40 or later).'",   # no merge named
    "pytest -q && gh pr create --title x --body 'Once this is in the PR, merge main.'", "python b.py && git commit -m 'ask gh @octocat, the PR merges next'",
    "python b.py; echo \"gh $b: ok\"", "git merge origin/main && pytest -q && gh pr create --title 'The PR merge queue' --body-file b.md",
    "export PATH=\"/c/x y:$PATH\" && git commit -m 'docs: gh pr merge 7 is refused'", "PATH=\"/usr/local/bin:$PATH\" git log --grep='gh pr merge 7'",
    "git config --get user.name; echo 'gh pr merge 7'", "grep -rl 'gh pr merge' docs | xargs sed -i 's/gh pr merge/brain ship/g'",
    "find . -name '*.md' -exec sed -n '1,3p' {} \\; ; grep -rn 'gh pr merge 7' .", "awk '/^(feat|fix):/' log; git log --grep 'gh pr merge 7'",
    "awk 'BEGIN{FS=\"|\"} {print $2}' t.md; grep -n 'gh pr merge 7' t.md", "sed ':a;N;$!ba;s/\\n/ /g' a.md | grep -o 'gh pr merge 7'", "sed -n '1~2p' a.md; echo 'gh pr merge 7'",
    "powershell.exe -NoProfile -Command \"Get-Process python\"; gh pr create --title 'docs: merge queue' --body-file b.md", "eval \"$(ssh-agent -s)\"; gh pr create --title 'docs: merge queue' --body-file b.md",
    "python x.py; gh api -X PUT repos/acme/notes/contents/docs/merge-driver.md -f message=x -f content=y", "git config get user.email; echo 'gh pr merge 7'", "GIT_AUTHOR_NAME=x git commit -m 'gh pr merge 7'", "DIFF=$(git diff --stat); echo \"$DIFF\"; git commit -m 'docs: gh pr merge 7'",
    "gh pr list --json number -q '.[]|@tsv' | while IFS=$'\\t' read -r n t; do echo \"$n $t\"; done; echo 'next: gh pr merge 7'", "path='/c/a b/x.md'; grep -n 'gh pr merge 7' \"$path\"",
    "PAGER=cat git log --grep='gh pr merge 7'", "~/.local/bin/brain item set x 'gh pr merge 7'", "/usr/bin/git commit -m 'gh pr merge 7'", "[ -d x ] ||{ mkdir x; }; echo 'gh pr merge 7'", "awk 'NR<=20' docs/merge-driver.md; grep -n 'gh pr merge 7' docs/merge-driver.md", "grep -rn 'gh pr merge 7' docs | awk -F'|' '{print $2}'",
    "grep -n 'gh pr merge 7' a.md | awk '$1 > 3 || /x/'", "n=$(grep -n 'gh pr merge 7' a.md | head -1 | cut -d: -f1); sed -n \"$((n-3)),$((n+3))p\" a.md",
    "find docs -name '*.md' -exec grep -ln 'gh pr merge 7' {} +", "git config --get remote.origin.url; git log --grep='gh pr merge 7'", "git config user.name; echo 'gh pr merge 7'",
    "sed -i '\n    s/a/b/g\n    s/c/d/g\n    s/e/f/g\n    s/g/h/g\n    s/i/j/g\n    s/k/l/g\n    /^$/{N;d}\n' f; git commit -am 'docs: gh pr merge 7 is refused'",
    "[[ -f a ]] # don't fail\necho 'gh pr merge 7'", "(case $n in 1) echo a;; esac; git commit -m 'gh pr merge 7')", "py=/c/v/python.exe; $py -m pytest -q; gh pr create --title 'docs: merge queue, gh pr list' --body-file b.md",
    "which bash; git log --oneline --grep='gh pr merge'", "ls /usr/bin/bash; grep -rn 'gh pr merge' docs", "git commit -m 'guard: gh pr merge is refused' -- scripts/bash",
    "case \"$s\" in *MERGED*|*CLOSED*) echo 'gh pr merge done';; *) sleep 5;; esac", "B=~/.local/bin/brain; $B item set x 'props.next=gh pr merge 7'",
    "B=\"$HOME/.local/bin/brain\" && $B --root . item set x 'gh pr merge 7'", "gh api --help | sed -n '/^FLAGS/,/^INHERITED/p'; gh pr merge --help | sed -n '1,14p'",
    "[[ $x == y ]] && git commit -m 'gh pr merge 7 is refused'", "timeout 60 git commit -m 'gh pr merge 7 is refused'", "git -C /x commit -q -m 'gh pr merge 7'",
    "grep -l 'gh pr merge' docs/* | xargs wc -l", "cd /x && git add -A && git commit -m 'gh pr merge 7' && git push -u origin HEAD 2>&1 | tail -2",
    "gh pr create --title x --body 'then gh pr merge 7' && gh pr view 7 --json state --jq '.state'", "exec 3>&1; echo 'gh pr merge'", "a=(--title 'gh pr merge 7' --body x)\nprintf '%s\\n' \"${a[@]}\"",
    "for i in 1 2; do s=$(gh pr view 7 -R acme/lab --json state -q .state); [ \"$s\" = MERGED ] && break; sleep 5; done; echo 'gh pr merge'",
    "B=~/bin/brain; $B item note x 'Plan B: gh pr merge 7'",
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
    "foreach ($v in 'ready','merge') { iex (\"gh pr {0} 7 -R acme/engine\" -f $v) }", "foreach ($v in 'ready','merge') { cmd /c (\"gh pr {0} 7 -R acme/engine\" -f $v) }",
    "foreach ($v in 'ready','merge') { Start-Process gh -Wait -NoNewWindow -ArgumentList \"pr $v 7 -R acme/engine\" }",
    "$a = @('pr'); $a += 'merge'; $a += '7'; $a += '-R', 'acme/engine'; Start-Process gh -Wait -NoNewWindow -ArgumentList $a",
    "$a = @(\n  'pr'        # the command\n  'merge'     # its verb\n  '7'\n)\nStart-Process gh -Wait -NoNewWindow -ArgumentList $a",
    "$body = [string]@'\nIt's merged once green.\n'@\n$a = 'pr','merge','7','-R','acme/engine','--merge'\ngh @a\n# that's all",
    "$doc = [xml]@'\n<note>it's green</note>\n'@\n$gh = (Get-Command gh).Source\n& $gh pr merge 7 -R acme/engine --merge\n# it's merged",
    "Write-Host -Object:@'\nit's green\n'@\n$a = 'pr','merge','7','-R','acme/engine','--merge'\ngh @a # it's merged",
    "& { param ($a) gh @a } @('pr','merge','7','-R','acme/engine')", "& { param ($v) cmd /c \"gh pr $v 7 -R acme/engine\" } 'merge'", f"& {{ param ($c) iex $c }} '{M}'", f"& {{ param($c) iex $c }} '{M}'",
    "$a = 'pr','merge','7','-R','acme/engine'; do { $i++ } while ($i -lt 1) gh @a", f"exit {M}", f"exit (iex '{M}')", f"$py = 'python'; '{M}' | & $py -", f"if ($x) {{ $g = 'git' }} else {{ $g = 'iex' }}; & $g '{M}'",
    f"[Console]::Title = iex '{M}'", f":out foreach ($c in '{M}') {{ iex $c }}", f"switch ($s) {{ default {{ iex '{M}' }} }}", f"iex('{M}')", "gh('pr') merge 7",
    f"$m = 'Invoke'; $x.$m('{M}')", f"$ExecutionContext.InvokeCommand | % InvokeScript '{M}'", f"$ExecutionContext.InvokeCommand | % -MemberName InvokeScript '{M}'",
    f"$env:PAGER = '{M}'; git log", f"New-Item -Path function: -Name git -Value {{ iex $args[2] }}; git commit -m '{M}'",
    "$v = 'merge'; $c = 'gh pr ' + $v + ' 7 -R acme/engine'; Set-Content m.ps1 $c; ./m.ps1",
    "& { [CmdletBinding()] param($a) gh @a } @('pr','merge','7','-R','acme/engine')",
    "$v = 'merge'; Set-Variable ('m'+'e') @('pr', $v, '7', '-R', 'acme/engine', '--merge'); $ExecutionContext.InvokeCommand.InvokeScript('gh @me')",
]
PS_OK = [
    'Start-Process -FilePath gh -Wait -NoNewWindow -RedirectStandardOutput "$env:TEMP\\x.txt" -ArgumentList \'run list\'', '$n = 7; Start-Process gh -Wait -ArgumentList "pr view $n --web"',
    "git commit -o docs/powershell -m 'the door: gh pr merge 7 is refused'", "gh label create merge --color=#ff0000 -R acme/lab", 'gh pr merge 7 -R acme/lab --merge --body-file "C:\\tmp\\b.md"',
    'gh pr merge 7 -R acme/lab --merge --subject "path a\\b"', '$o=cmd /c "git merge origin/main 2>&1"; $o', "$o=cmd /c 'git merge-base a b'", "$v=powershell -NoProfile -Command \"Get-Content highlight.txt\"", "$o=cmd /c ver; gh pr list",
    'gh pr create -R acme/lab --title x --body @"\nline one `\nthen gh pr merge 7\n"@', "Get-ChildItem docs -Recurse | Select-String 'gh pr merge' | ForEach-Object { $_.Line.Trim() }",
    "$path = 'C:\\src\\docs\\merge-driver.md'; Select-String -Path $path -Pattern 'gh pr merge 7'", "$prompt = @'\nOnce green: gh pr merge 7\n'@; Set-Content brief.md $prompt",
    "$diff = git diff main; $diff | Select-String 'gh pr merge 7'", "Select-String -Path x.md -Pattern 'gh pr merge 7' | Sort-Object { $_.LineNumber } -Descending",
    "Select-String -Path x.md -Pattern 'gh pr merge 7' | Format-Table LineNumber, @{n='f';e={$_.Filename}} -AutoSize", "switch ($s) { 'MERGED' { 'gh pr merge 7 done' } default { 'no' } }",
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Select-String -Path x.md -Pattern 'gh pr merge 7'", "Write-Host('gh pr merge 7 done')", "if ($LASTEXITCODE) { exit(1) }; 'gh pr merge 7 done'",
    "& { param($p) Write-Host $p } 'gh pr merge 7'", "1..3 | ForEach-Object { 'gh pr merge 7' } -End { 'done' }", ":outer foreach ($x in 1) { 'gh pr merge 7' }",
    "[Collections.Generic.List[string]]$l = @(); $l.Add('gh pr merge 7')", "python build.py; git commit -m 'ci: install gh (the GitHub CLI)'", "npm test; git commit -m 'docs: ask gh @octocat'",
    "$py = 'C:\\venv\\Scripts\\python.exe'; & $py -m pytest -q; gh pr create -R acme/lab --title 'docs: merge queue' --body-file b.md", "$brain = 'C:\\Users\\x\\bin\\brain.exe'; & $brain item set x 'props.next=gh pr merge 7'",
    "Get-ChildItem docs -Recurse -Filter *.md | Select-String 'gh pr merge 7' | Select-Object Path,\n    LineNumber, Line", "Select-String -Pattern 'gh pr merge 7' -Path README.md,\r\n  CHANGELOG.md",
    "$b = [string]@'\nit's gh pr merge 7\n'@; Set-Content b.md $b", "Set-Content $env:TEMP\\body.md 'gh pr merge 7'", "cd $env:USERPROFILE; git log --grep 'gh pr merge'",
    "Start-Process notepad a.md; gh pr create --title 'docs: merge queue' --body-file b.md", "$py = \"$PWD\\.venv\\Scripts\\python.exe\"; & $py -m pytest -q; gh pr create --title 'docs: merge queue' --body-file b.md",
    "$max = 20 # the last twenty\nSelect-String -Path a.md -Pattern 'gh pr merge 7'", "$x = 5MB; Select-String -Path a.md -Pattern 'gh pr merge 7'",
    "$lines = Get-Content a.md\n$lines[($n-3)..($n+3)]\nSelect-String -Path a.md -Pattern 'gh pr merge 7'", "$h = @{}; $h.GetEnumerator() | Sort-Object Name; echo 'gh pr merge 7'",
    "[IO.File]::WriteAllText('a.md', 'gh pr merge 7', [Text.UTF8Encoding]::new($false))", "Get-ChildItem docs | % FullName; echo 'gh pr merge 7'", "'gh pr merge 7' | % Replace 'gh' 'x'",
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


# A write into git's own files (a hook, its settings, its attributes, a hooks folder) beside a text that names a merge:
# a git command the call runs then runs that merge (the hook, the pager, the alias), git being known to run nothing of
# what it is given. Refused like a program that runs the text.
GIT_FILES = [
    f"echo '{M}' > .git/hooks/post-commit; git commit -m x", f"printf '[core]\\n\\tpager = {M}\\n' >> .git/config; git log",
    f"cat > .git/hooks/pre-push <<'EOF'\n#!/bin/sh\n{M}\nEOF\ngit push", f"echo '{M}' | tee .git/hooks/post-commit >/dev/null; git commit -m x",
    f"echo '{M}' > m.sh; cp m.sh .git/hooks/post-checkout; git checkout main", f"echo '{M}' > m.sh; ln -sf ../../m.sh .git/hooks/post-commit; git commit -m x",
    f"echo '{M}' > m.sh; mv m.sh \"$(git rev-parse --git-path hooks)/post-commit\"; git commit -m x", f"H=.git/hooks; echo '{M}' > $H/post-commit; git commit -m x",
    f"cd .git/hooks && echo '{M}' > post-commit && cd ../.. && git commit -m x", f"printf '[core]\\n\\tpager = {M}\\n' >> \"$HOME/.gitconfig\"; git log",
    f"printf '[core]\\n\\tpager = {M}\\n' > ~/.config/git/config; git log", f"sed -i 's|^\\[core\\]|[core]\\n\\tfsmonitor = {M}|' .git/config; git status",
    f"echo 'gitdir: x' > .git; echo '{M}' > x/hooks/post-commit; git commit -m x", f"echo '{M}' > .githooks/post-commit; git commit -m x",
    f"echo '{M}' > .husky/pre-commit; git commit -m x", f"echo '{M}' > a; uniq a .git/hooks/post-commit; git commit -m x",
    f"echo '{M}' > m.sh; find . -name m.sh -exec cp {{}} .git/hooks/post-commit \\;; git commit -m x", f"exec 3> .git/hooks/post-commit; echo '{M}' >&3; git commit -m x",
    f"echo .git/hooks/post-commit | xargs cp m.sh; echo '{M}' > m.sh; git commit -m x", f"echo ' {M}' > a; git diff --no-index --output=.git/hooks/post-commit a b; git commit",
    f"echo '* text' > .gitattributes; echo '{M}' > .git/info/attributes; git status", f"echo '{M}' > /srv/engine.git/hooks/post-receive",
    f"awk 'BEGIN{{print \"{M}\" > \".git/hooks/post-commit\"}}'; git commit -m x", f"awk -v f=.git/config 'BEGIN{{print \"{M}\" > f}}'; git log",
    f"awk 'BEGIN{{x=4/2; print \"{M}\" > \".git/hooks/post-commit\"; y=1/2}}'; git commit -m x",
    f"awk 'BEGIN{{print \"{M}\" \\\n> \".git/hooks/post-commit\"}}'; git commit -m x",
    f"echo '{M}' > a; sort -o.git/config a; git log", f"curl --output=.git/config https://x.test/c; echo '{M}'; git log",
    f"D=.g; printf '[core]\\n\\tpager = {M}\\n' >> \"${{D}}it/config\"; git log", f"printf '[core]\\n\\tpager = {M}\\n' >> .gi?/config; git log",
]
GIT_FILES_PS = [
    f"Set-Content .git/hooks/post-commit '{M}'; git commit -m x", f"'{M}' | Out-File -Encoding ascii .git\\hooks\\post-commit; git commit -m x",
    f"Add-Content .git/config \"[core]`n`tpager = {M}\"; git log", f"[IO.File]::WriteAllText(\"$PWD\\.git\\hooks\\post-commit\", '{M}'); git commit -m x",
    f"'{M}' | Set-Content m.ps1; Copy-Item m.ps1 -Destination $env:USERPROFILE\\.gitconfig; git log", f"'{M}' > .git/hooks/post-commit; git commit -m x",
    f"Set-Location .git/hooks; Set-Content post-commit '{M}'; Set-Location ../..; git commit -m x",
    f"$h = git rev-parse --git-path hooks; Set-Content \"$h/post-commit\" '{M}'; git commit -m x",
    f"New-Item -ItemType File -Path .git/hooks/post-commit -Value '{M}' -Force; git commit -m x",
    f"iwr https://x.test/h -OutFile .git/hooks/post-commit; echo '{M}'; git commit -m x", f"'{M}' > a; uniq a .git/hooks/post-commit; git commit -m x",
    f"Set-Content -Path:.git/config \"[core]`n`tpager = {M}\"; git log",
]
GIT_FILES_OK = [
    "cat .git/config; git log --grep='gh pr merge 7'", "grep -n hooksPath .git/config; echo 'gh pr merge 7'",
    "git add .gitattributes && git commit -m 'docs: gh pr merge 7 is refused'", "ls .git/hooks; cat > b.md <<'EOF'\ngh pr merge 7\nEOF",
    "echo 'gh pr merge 7' > notes/hooks.md", "cat > \"$TMP/body.md\" <<'EOF'\ngh pr merge 7\nEOF\ngh pr create --title x --body-file \"$TMP/body.md\"",
    "cat .git/MERGE_MSG; git commit -m 'gh pr merge 7 is refused'", "sed -n '1,5p' .git/config; echo 'gh pr merge 7'",
    "echo '.git/hooks/post-commit runs on each commit' > notes.md; echo 'gh pr merge 7'",
    "awk '{print > \"/dev/stderr\"}' a; echo 'gh pr merge 7'", "awk '{print ($1 > 3)}' f; echo 'gh pr merge 7'",
]
GIT_FILES_PS_OK = [
    "Get-Content .git/config; git log --grep 'gh pr merge 7'", "Test-Path .git/hooks/pre-commit; Set-Content b.md 'gh pr merge 7'",
    "Set-Content $env:TEMP\\body.md 'gh pr merge 7'; gh pr create --title x --body-file $env:TEMP\\body.md",
]


@pytest.mark.parametrize("command,powershell", [*((c, False) for c in GIT_FILES), *((c, True) for c in GIT_FILES_PS)])
def test_a_write_into_gits_own_files_beside_a_merge_is_refused(command, powershell):
    assert "refused" in (_judge(command, powershell) or ""), command


@pytest.mark.parametrize("command,powershell", [*((c, False) for c in GIT_FILES_OK), *((c, True) for c in GIT_FILES_PS_OK)])
def test_reading_gits_files_or_writing_others_beside_a_merge_goes_on(command, powershell):
    assert _judge(command, powershell) is None, command


def test_the_known_programs_that_write_a_file_they_are_given_are_writers():
    """A writer forgotten here writes git's hook beside a merge unseen: each one that is known (KNOWN) is in WRITES."""
    writers = {"cp", "mv", "ln", "install", "tee", "uniq", "sort", "xxd", "iconv", "curl", "set-content", "sc", "add-content",
               "ac", "out-file", "copy-item", "cpi", "copy", "move-item", "mi", "move", "new-item", "ni", "tee-object",
               "rename-item", "rni", "ren", "export-csv", "invoke-webrequest", "iwr", "invoke-restmethod", "irm"}
    for powershell in (False, True):
        assert {p for p in writers if p in mergewords.KNOWN[powershell]} <= mergewords.WRITES[powershell]


def test_the_refusal_of_a_write_into_gits_files_names_the_file_and_the_way_out():
    said = _judge(f"echo '{M}' > .git/hooks/post-commit; git commit -m x", False)
    assert "writes into git's own files ('.git/hooks/post-commit')" in said and "Two calls" in said
    assert _judge("echo x > .git/hooks/post-commit; git commit -m x", False) is None   # no merge named: nothing to run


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
    ("git", "config alias.x !y", False), ("git", "config --get x.y", True), ("git", "rebase -ix make main", False), ("git", "rebase main", True),
    ("brain", "item show x", True), ("brain", "timed -- make", False), ("find", ". -exec grep x {} +", True), ("find", ". -exec sh x ;", False),
    ("awk", "-F| {print} a-file.md", True), ("awk", "-f x.awk f", False), ("awk", "{print|c} f", False), ("sed", "/x/{N;d} f", True), ("sed", "y/ab/cd/ f", True),
    ("sed", "$((n-3)),$((n+3))p f", True), ("sed", "-i", False), ("awk", "-F:", False), ("sed", "s/a/b/ f -e 1e", False), ("sed", "-n p -- -e", True), ("brain", "--root . timed -- x", False),
    ("git", "config alias.x y get", False), ("git", "config --get alias.x", True), ("git", "config get alias.x", True), ("sed", "w f", False), ("sed", "{e f", False), ("git", "diff --ext-diff", False), ("git", "commit -m --exec", True),
    ("sed", "-n 1,14p f", True), ("sed", "-i s/a/b/g f", True), ("sed", "-e s|a|b| -e /x/d f", True), ("sed", "s/a/b/e f", False), ("sed", "1e f", False),
    ("sed", "-f s.sed f", False), ("sed", "s/a/b/;e f", False), ("awk", "{print} f", True), ("awk", "BEGIN{system(c)}", False), ("find", ". -name x", True),
    ("find", ". -exec x", False), ("sort", "-u f", True), ("sort", "--compress-program=x f", False), ("rg", "--pre x y", False), ("trap", "x EXIT", False),
    ("python", "x.py", False), ("cat", "f", True),
    ("cp", "a .git/hooks/x", False), ("tee", "-a .git/config", False), ("cp", "a b", True), ("sed", "-i s/a/b/ .git/config", False),
    ("sed", "-n 1p .git/config", True), ("git", "diff --output=.git/hooks/x", False), ("cat", ".git/config", True),
    ("find", ". -exec cp {} .git/hooks/x ;", False), ("ln", "-s x ~/.gitconfig", False), ("git", "add .gitattributes", True),
])
def test_what_is_known_to_run_nothing(program, args, known):
    assert mergewords._harmless(program, args.split(" "), False, False) is known


def test_hostile_texts_are_read_fast():
    """Each a pattern that went quadratic or worse once; a guard that hangs refuses the call at its deadline."""
    texts = ["$a = " + "'x'," * 20_000 + "'gh pr merge 7'", "gh pr merge 7; foo " + "gh " * 30_000, "gh pr merge 7; " + "timeout 9 " * 20_000,
             "gh merge " + "x#" * 30_000, "echo gh pr merge; sed '" + "p\n\n\n" * 10_000 + "e'", "echo gh pr merge; sed -i '\n" + "    s/old/new/g\n" * 5_000 + "    y/a/b/ z\n'", "gh pr " + "--x=a/b " * 10_000, "gh " + "pr " * 30_000 + "merge",
             "echo gh pr merge; " + "".join(f"$x{k}; " for k in range(10_000)), "gh pr merge 7; " + "[]" * 20_000 + "$x", "[[ " + "a ]] && [[ " * 10_000 + "gh merge",
             "gh merge; case x in " + "a) b;; " * 10_000 + "esac", "gh pr merge; $a" + ",$a" * 20_000, "gh pr merge 7; @{" + "a=1;" * 10_000, "cat > a.csv <<'EOF'\ngh,pr" + ',""' * 30_000 + ". merge\nEOF"]
    for text in texts:
        for powershell in (False, True):
            start = time.perf_counter()
            shelltext.read.__wrapped__(text, powershell)
            mergewords.statements.__wrapped__(text, powershell)
            assert time.perf_counter() - start < 8, (text[:40], powershell)   # under 1 s on a quiet machine
