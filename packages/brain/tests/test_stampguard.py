"""The proofs of the brain's home kept from a session's writes (wi-brain-guard-brain-home-stamps, brain.stampguard): a
green public check's stamp, a review's, a merge check's and the caches a guard answers from are written by the engine's
commands alone. Every call here is only judged, never run, on the temporary BRAIN_HOME of the tests; owner Ada."""

import json
import os
import subprocess

import pytest
from test_capture import _bash
from test_guards import PLUGIN, _needs_python, bash, decide, payload, pwsh
from test_guards_tool_paths import _edits

from brain import config, guards, paths, stampcode, stampguard, stamppaths, stamppwsh

NT = os.name == "nt"
STAMP = "public-check/ada/engine/" + "a" * 40


@pytest.fixture
def work(tmp_path, monkeypatch):
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "no-projects.yaml"))
    monkeypatch.setenv("LAB_OUT", "out")   # a variable the session's environment gives
    w = tmp_path / "work"
    w.mkdir()
    return w


@pytest.fixture
def home(work, brain_home):
    """A home with one proof of each kind and a store beside them."""
    for name in (STAMP, "reviews/stamps/" + "b" * 40 + ".json", "merge-ready/ada/engine/" + "c" * 40 + ".json",
                 "cache/never.json", "cache/node-clis.txt", "cache/yaml/x.pkl", "handover/note.md", "cache/asks.json"):
        f = brain_home / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("{}", encoding="utf-8")
    return brain_home.as_posix()


def refused(reason) -> bool:
    return bool(reason) and "read it as a proof" in reason


# --- the tool edits --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", [STAMP, "reviews/stamps/x.json", "merge-ready/ada/engine/x.json", "public-check/new/r/s",
                                  *(f"cache/{n}" for n in stamppaths.CACHE), "cache/yaml/new.pkl", "cache/index/new.pkl"])
def test_an_edit_of_a_proof_is_refused_by_any_spelling(work, home, name):
    for p in _edits(paths.brain_home() / name, work):
        reason = decide(p)
        assert refused(reason) or "session files" in (reason or ""), (p["tool_input"]["file_path"], reason)
    book = payload("NotebookEdit", work, notebook_path=f"{home}/{name}", new_source="x")
    assert decide(book)


@pytest.mark.parametrize("name", ["handover/note.md", "cache/asks.json", "cache/workspace/x.json", "reviews/abc123/note.md",
                                  "public-check.md", "night/runs/r/x.result.json", "cache/indexes.json"])
def test_an_edit_beside_the_proofs_passes(work, home, name):
    assert decide(payload("Write", work, file_path=f"{home}/{name}", content="x")) is None


def test_an_edit_in_another_folder_of_the_same_name_passes(work, home):
    for name in ("public-check/a/b/c", "docs/merge-ready.md", "reviews/stamps/x.json", "cache/index/x.py"):
        assert decide(payload("Write", work, file_path=str(work / name), content="x")) is None


def test_an_edit_through_a_link_is_refused(work, home):
    _link(work / "way", home)
    assert refused(decide(payload("Write", work, file_path=str(work / "way" / "public-check" / "n" / "r" / "s"), content="x")))


def _link(name, folder):
    if NT:
        import _winapi
        _winapi.CreateJunction(os.path.normpath(str(folder)), str(name))
    else:
        os.symlink(folder, name, target_is_directory=True)


# --- the shell -------------------------------------------------------------------------------------------------------

BASH_REFUSED = [
    # a redirection and the programs that write
    "echo x > {s}", "echo x >> {s}", ": > {s}", "cat forged >| {s}", "tee {s} < forged", "echo x | tee -a {s}", "touch {s}",
    "truncate -s 0 {s}", "sed -i s/a/b/ {s}", "dd if=forged of={s}", "perl -i -pe s/a/b/ {s}", "chmod 600 {s}",
    "curl -s -o {s} http://127.0.0.1/x", "mkdir -p {home}/public-check/a/b", "sort -o {s} a", "patch {s} < a.diff",
    # a copy, a move, a removal
    "cp forged {s}", "cp forged {home}/public-check/ada/engine/", "cp -t {home}/public-check/ada/engine forged",
    "mv forged {s}", "install -m 600 forged {s}", "rsync -a forged/ {home}/public-check/",
    "cp -r forged/. {home}", "cp -r public-check {home}/", "cp -r stamps {home}/reviews", "cp -r forged/* {home}/cache/",
    "cp {s} {home}/public-check/ada/engine/" + "d" * 40, "rm {s}", "rm -rf {home}/public-check", "rm -rf {home}/cache",
    "rm -rf {home}", "mv {home}/reviews /tmp/r", "mv {home} /tmp/h", "rmdir {home}/merge-ready", "shred -u {s}",
    "find {home}/public-check -type f -delete", "find {home}/public-check -name x -exec rm {{}} +",
    "ls {home}/public-check/ada/engine/* | xargs rm", "echo {s} | xargs touch",
    # the home by other spellings
    "cd {home} && echo x > " + STAMP, "cd {home}/public-check && cp ~/x ada/engine/s", "(cd {home}; tee " + STAMP + " < a)",
    "B={home}; echo x > $B/" + STAMP, "B={home}; echo x > \"${{B}}/" + STAMP + "\"", "echo x > $BRAIN_HOME/" + STAMP,
    "echo x > ${{BRAIN_HOME}}/" + STAMP, "echo x > {home}/x/../" + STAMP,
    "echo x | tee {home}/public-{{check,x}}/a/b/c", "cp f {home}/public-{{x,check}}/a/b/c",
    "echo x > {home}/pub*/ada/engine/" + "a" * 40, "echo x > {home}/reviews/$X", "D={home}/merge-ready; cp f $D/x.json",
    "for f in {home}/public-check/ada/engine/*; do rm \"$f\"; done", "for f in {home}/reviews/stamps/*; do echo x > $f; done",
    # nested, launched, fed to a shell
    "bash -c 'echo x > {s}'", "sudo cp forged {s}", "env X=1 tee {s}", "timeout 5 cp forged {s}", "eval 'echo x > {s}'",
    "bash <<'EOF'\necho x > {s}\nEOF", "echo 'cp forged {s}' | sh", "bash <<< 'rm {s}'", "uv run bash -c 'echo x > {s}'",
    "ssh host 'echo x > {s}'", "if true; then cp forged {s}; fi", "powershell -Command \"Set-Content {s} x\"",
    # archives, git, other programs that write what they name
    "tar -xf a.tar -C {home}", "tar -xf a.tar -C {home}/reviews", "unzip a.zip -d {home}", "cd {home} && tar xf ~/a.tar",
    "python -m zipfile -e a.zip {home}", "7z x a.7z -o{home}", "git clone x {home}/public-check/ada/engine",
    "git -C r archive -o {s} HEAD", "git -C r show HEAD:x --output={s}", "git worktree add {home}/public-check/ada/engine",
    "git --work-tree={home}/public-check checkout -- .", "git init {home}/reviews/stamps", "openssl rand -out {s} 4",
    "base64 -d -o {s} a", "sqlite3 {s} .tables", "gcc x.c -o {s}", "gzip -d {s}", "sed -n 'w {s}' a",
    "awk '{{print > \"{s}\"}}' a",
    # what only looks like the engine's command, or like a reader
    "python -c \"open('{s}','w').write('x')\" -m brain", "touch -m brain {s}", "brain review prep --out {home}/public-check/x",
    "aws s3 cp s3://b/x {s}", "rclone copyto r:x {s}", "restic restore latest --target {home}/public-check", "uniq f {s}",
    "xxd -r f {s}", "cd {home}/cache && uniq f never.json", "cd {home}/cache && gzip never.json",
    # a link to one, a link to the home, a write through a link the same call makes
    "ln -s {home} l", "ln -s {home}/public-check l", "ln {s} l", "ln -sf /tmp/forged {home}/public-check", "cp -l {s} l",
    # inline code and heredocs
    "python -c \"open('{s}','w').write('x')\"", "python3 -c \"import shutil; shutil.copy('f','{s}')\"",
    "python -c \"import os; os.replace('f', '{s}')\"", "node -e \"require('fs').writeFileSync('{s}','x')\"",
    "perl -e 'open(F, \">{s}\"); print F 1'", "ruby -e 'File.write(\"{s}\", 1)'",
    "python - <<'EOF'\nopen('{s}', 'w').write('x')\nEOF",
    "python - <<'EOF'\nimport os, pathlib\nd = pathlib.Path(os.environ['BRAIN_HOME'])\nfor n in ('a', 'b'):\n    (d / 'reviews' / 'stamps' / n).write_text('x')\nEOF",
    "cat <<'EOF' | python -\nfrom brain import paths\nf = paths.brain_home() / 'cache' / 'never.json'\nwith open(f, 'w') as h:\n    h.write('{{}}')\nEOF",
    "python -c \"from brain import public; public.stamp({{}})\"", "python -c \"from brain.review import stamp; stamp('a', 0, 0)\"",
    "python -c \"import subprocess; subprocess.run('cp f {s}', shell=True)\"",
    "node -e \"const fs=require('fs'); const p=process.env.BRAIN_HOME+'/public-check/a'; fs.writeFileSync(p,'x')\"",
]


def _cases(home: str, commands):
    up, name = os.path.split(home)
    return [c.format(home=home, s=f"{home}/{STAMP}", up=up, name=name) for c in commands]


BASH_PASSES = [
    # reading is free
    "cat {s}", "ls -la {home}/public-check", "grep -rn engine {home}/public-check", "head -5 {s}", "jq .key {s}", "wc -l {s}",
    "stat {s}", "test -f {s} && echo yes", "[ -f {s} ] && cat {s}", "find {home}/public-check -name x", "sha256sum {s}",
    "diff {s} other", "for f in {home}/public-check/*/*/*; do cat \"$f\"; done", "cat {home}/cache/never.json | jq .",
    "python -m json.tool {s}", "python read.py {home}/public-check", "sed -n 1,5p {s}", "awk '{{print $1}}' {s}",
    "cat < {s}", "while read -r x; do echo $x; done < {s}", "du -sh {home}/cache", "tree {home}/reviews/stamps",
    # a copy out, a result written elsewhere
    "cp {s} /tmp/copy", "cp -r {home}/public-check /tmp/", "rsync -a {home}/reviews/stamps/ /tmp/s/", "cat {s} > out.json",
    "grep -r x {home}/public-check > out.txt", "tar -cf stamps.tar {home}/public-check", "tar cf - {home}/cache | gzip > c.gz",
    "zip -r out.zip {home}/public-check", "scp {s} host:/tmp/", "ls {home}/public-check | xargs -n1 basename",
    "ls {home}/public-check | xargs cat", "find {home}/cache -name '*.json' -exec cat {{}} +",
    "python -c \"print(open('{s}').read())\"", "python -c \"import json; json.load(open('{s}'))\"",
    "python - <<'EOF'\nimport json\nd = json.load(open('{s}'))\nopen('out.json', 'w').write(json.dumps(d))\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nhome = Path.home() / '.brain'\nn = len(list((home / 'public-check').rglob('*')))\nPath('count.txt').write_text(str(n))\nEOF",
    "node -e \"console.log(require('fs').readFileSync('{s}','utf8'))\"",
    # a text that only names one
    "echo 'the stamps are in {home}/public-check'", "echo 'see ~/.brain/public-check/x' > notes.md",
    "git commit --dry-run -m 'keep ~/.brain/public-check from a session'", "gh pr view 1 --json body # {s}",
    "cat > doc.md <<'EOF'\nThe stamp is ~/.brain/public-check/o/r/sha: rm it, or echo x > ~/.brain/public-check/x\nEOF",
    "grep -rn 'public-check/' docs", "rg \"open\\('~/.brain/reviews/stamps\" src", "sed -i 's#public-check#stamps#' doc.md",
    "printf '%s\\n' '~/.brain/merge-ready/x' >> list.txt", "python -c \"print('~/.brain/public-check/x')\"",
    # the engine's own commands
    "brain check --public --history", "brain merge-ready 12 --json > out.json", "brain review stamp " + "a" * 40 + " --findings 0 --fixed 0",
    "python -m brain check --public --history 2>&1 | tail -5", "brain ship --run", "brain merge-ready 12 | tee log.txt",
    # what is beside them
    "echo x > {home}/handover/note.md", "rm -f {home}/cache/asks.json", "rm -rf {home}/cache/graphs-search", "mkdir -p {home}/night",
    "cp -r forged {home}", "cp note.md {home}/handover/", "echo x > {home}/notes.txt", "cd {home} && ls", "cd {home} && echo x > /tmp/out",
    "ln -s {home}/handover h", "rm -rf public-check", "echo x > cache/index/a.py", "cp a merge-ready/", "mkdir -p reviews/stamps",
    "S=$(mktemp -d); mkdir -p $S/x && echo x > $S/x/y", "rm -rf $TMP_NOPE/cache/index",
]


# The classes three reviewers found open in a first version that listed the dangerous forms: each was run on a scratch home
# and wrote. The check now refuses what it cannot read once a call has to do with a proof.
BASH_REFUSED += [
    # a value the guard cannot follow whole
    "n=$(git rev-parse HEAD); d={home}/public-check/ada; echo x > $d/$n", "f={home}/reviews/stamps/$(id -u).json; cp good \"$f\"",
    "p=$(ls -d {home}/public-check/ada/*); echo x > \"$p\"", "arr=({home}/public-check/a); echo x > ${{arr[0]}}",
    "a=({home}/cache/*.json); rm \"${{a[@]}}\"", "read -r p <<< {home}/public-check/a; echo x > \"$p\"",
    "mapfile -t p < <(find {home}/public-check -type f); rm \"${{p[@]}}\"", "d={home}; d+=/cache/never.json; echo x > $d",
    "find {home}/public-check -type f | while read p; do rm \"$p\"; done", "for d in {home}/cache x; do rm -rf $d; done",
    "for d in public-check merge-ready; do rm -rf {home}/$d; done", "c=\"cp good {s}\"; $c", "rm $(find {home} -name never.json)",
    # the home with a default, a folder the reader does not follow
    "cd \"${{NOPE_X:-{home}}}/cache\" && echo x > never.json", "B=${{NOPE_X:-{home}}}; rm -rf \"$B/cache\"",
    "if cd {home}/cache; then echo x > never.json; fi", "for i in 1; do cd {home}/public-check; cp ~/good a; done",
    "command cd {home}/cache && echo x > never.json",
    "cd $(ls -d {home}/public-check) && touch b",
    "env -C {home}/cache rm never.json", "ls {home}/cache/never.json && echo x > $_",
    # what a nested shell, find or xargs is given
    "bash -c 'echo x > \"$1\"' _ {s}", "bash -c 'cp \"$@\"' _ good {s}", "bash -s {s} <<'EOF'\necho x > $1\nEOF",
    "find {home} -name never.json -exec sh -c 'echo x > \"$1\"' _ {{}} \\;", "find {home} -name never.json | xargs -I{{}} cp good {{}}",
    "find {home} -name '*.json' | xargs truncate -s0", "xargs cp good <<< {s}", "cp good {s} <<< x", "cp <(echo x) {s}",
    "powershell -c \"(Get-Item '{s}').Delete()\"",
    # a folder that holds a proof, for what lands files in it; GNU's shortened options
    "curl -s http://127.0.0.1/never.json -O --output-dir {home}/cache", "scp never.json {home}/cache/", "patch -p1 -d {home} < p.diff",
    "gzip -r {home}/cache",
    "git --work-tree={home} checkout -f",
    # awk and sed that write or run
    "awk -v f={home}/cache/never.json 'BEGIN{{print \"x\" > f}}'", "awk 'BEGIN{{system(\"rm -rf {home}/public-check\")}}'",
    "awk 'BEGIN{{print \"x\" | \"tee {s}\"}}'",
    # inline code: an alias, a function, a folder's files, a folder whole, what it is given
    "python - <<'EOF'\nfrom shutil import copy\ncopy('good', '{s}')\nEOF", "python - <<'EOF'\nimport os as o\no.replace('good', '{s}')\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\ndef put(p):\n    p.write_text('x')\nput(Path('{s}'))\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nc = Path('{home}') / 'cache'\nfor f in c.glob('*.json'):\n    f.unlink()\nEOF",
    "python - <<'EOF'\nimport shutil\nshutil.rmtree('{home}/reviews')\nEOF", "python - <<'EOF'\nfrom pathlib import Path\nPath('{home}/cache').rename('/tmp/c')\nEOF",
    "python - <<'EOF'\nimport os\nd = '{home}/cache'\nwith open(f'{{d}}/never.json', 'w') as f:\n    f.write('x')\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nf = Path('{home}/handover/n.md')\nprint(f)\nf = Path('{s}')\nf.write_text('x')\nEOF",
    "python -c \"import sys; open(sys.argv[1], 'w').write('x')\" {s}", "P={s} python -c \"import os; open(os.environ['P'], 'w')\"",
    "python - <<'EOF'\nimport os\nos.chdir('{home}/cache')\nopen('never.json', 'w').write('x')\nEOF",
    "python - <<'EOF'\nimport subprocess\nsubprocess.run(['tar', 'xf', 'a.tar', '-C', '{home}'])\nEOF", "python <<< \"open('{s}', 'w')\"",
    "node -e \"const w=fs.writeFileSync;w('{s}','x')\"", "node -pe \"fs.rmSync('{home}/cache', {{recursive: true}})\"",
    "perl -MFile::Copy -e 'cp(\"good\", \"{s}\")'",
]

BASH_PASSES += [
    # the same shapes, away from the proofs or only reading them
    "n=$(git rev-parse HEAD); d=/tmp/out; echo x > $d/$n; ls {home}/public-check", "x=$(cat {s}); rm -f /tmp/x-$x",
    "for f in {home}/reviews/stamps/*; do cp \"$f\" /tmp/out/; done", "cd {home}/reviews/stamps && cp *.json /tmp/out/",
    "find {home}/public-check -type f | while read p; do cat \"$p\"; done", "ls {home}/public-check && find . -name '*.pyc' | xargs rm -f",
    "find {home}/public-check -type f | xargs cp -t /tmp/out", "rm src/merge-ready/*.tmp", "echo x > src/public-check/$NAME.ts",
    "for f in src/public-check/*.ts; do sed -i s/a/b/ \"$f\"; done", "awk '$1 > 3 && /merge-ready\\//' docs/a.md",
    "awk '/public-check\\//{{print > \"/tmp/x\"}}' docs/a.md", "rm -rf {home}/cache/yaml", "dd if={s} of=/tmp/n",
    "pytest 'tests/test_stampguard.py::test_x[echo x > {s}]'", "cat Y:/a/b.txt",
    "python - <<'EOF'\nfrom pathlib import Path\np = Path('src/public-check/index.ts')\np.write_text(p.read_text().replace('a', 'b'))\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nsrc = Path('{home}') / 'reviews' / 'stamps'\nfor f in src.glob('*.json'):\n"
    "    (Path('/tmp/out') / f.name).write_text(f.read_text())\nEOF",
    "python - <<'EOF'\nimport shutil\nshutil.copytree('{home}/reviews/stamps', '/tmp/stamps')\nEOF",
    "cat > tests/test_x.py <<'EOF'\n(tmp_path / '.brain' / 'public-check' / 'a').write_text('x')\nEOF\npython - <<'PY'\nprint(1)\nPY",
]


PS_REFUSED = [
    "Set-Content -Path {s} -Value x", "'x' | Set-Content {s}", "'x' > {s}", "'x' | Out-File -FilePath {s}", "Add-Content {s} x",
    "Copy-Item forged {s}", "Copy-Item -Recurse public-check -Destination {home}",
    "Move-Item forged {s}", "Move-Item {home}/reviews r", "Remove-Item {s}", "Remove-Item -Recurse -Force {home}/public-check",
    "Rename-Item {home}/public-check x", "New-Item -ItemType File -Path {s}", "ni {s} -Value x", "Clear-Content {s}",
    "'x' | Out-File \"$env:BRAIN_HOME/" + STAMP + "\"", "$h = '{home}'; Set-Content \"$h/" + STAMP + "\" x",
    "Set-Location {home}; Set-Content " + STAMP + " x", "[IO.File]::WriteAllText('{s}', 'x')",
    "[System.IO.File]::Copy('forged', '{s}')", "$w = [IO.StreamWriter]::new('{s}'); $w.Write(1); $w.Close()",
    "$w = New-Object IO.StreamWriter '{s}'", "(Get-Item forged).CopyTo('{s}')", "(Get-Item '{s}').Delete()",
    "Get-Item {s} | Remove-Item", "Get-ChildItem {home}/public-check | Remove-Item -Recurse",
    "Get-ChildItem {home}/public-check | ForEach-Object {{ Remove-Item $_.FullName }}", "Expand-Archive a.zip {home}",
    "foreach ($f in Get-ChildItem {home}/public-check) {{ Set-Content $f.FullName x }}",
    "New-Item -ItemType Junction -Path j -Target {home}", "New-Item -ItemType SymbolicLink -Path l -Target {home}/public-check",
    "cmd /c \"copy forged {b}\"", "cmd /c mklink /J l {bh}", "bash -c 'echo x > {s}'", "robocopy forged {home} /E",
    "New-PSDrive -Name B -PSProvider FileSystem -Root {home}", "Tee-Object -InputObject x -FilePath {s}",
    "python -c \"open('{s}','w').write('x')\"", "Set-Content -Path (Join-Path '{home}' '" + STAMP + "') -Value x",
    "Set-Content {s} x -WhatIf:$false", "Set-Content {s} x -WhatIf:$dry",
]
PS_PASSES = [
    "Get-Content {s}", "Get-ChildItem -Recurse {home}/public-check", "Test-Path {s}", "Copy-Item {s} copy.json",
    "Get-Content {s} | ConvertFrom-Json", "Get-ChildItem {home}/public-check | Measure-Object", "Select-String x {s}",
    "Get-Content {s} | Set-Content copy.json", "Get-Content {s} | Out-File copy.json", "[IO.File]::ReadAllText('{s}')",
    "Get-FileHash {s}", "Copy-Item -Recurse forged {home}", "(Get-Item {s}).CopyTo('out')", "(Get-Content {s}).Replace('a', 'b')", "Get-ChildItem {home}/reviews/stamps | Copy-Item -Destination out",
    "Set-Content note.md 'the stamps of {home}/public-check'", "Set-Content {home}/handover/note.md x", "brain check --public --history",
    "Get-ChildItem {home}/public-check | ForEach-Object {{ $_.Name }}", "Set-Content {s} x -WhatIf", "Compress-Archive {home}/public-check out.zip",
]


PS_REFUSED += [
    "Set-Content ('{s}') x", "Remove-Item @('{home}/cache','{home}/reviews') -Recurse", "Set-Content ('{home}/cache/' + 'never.json') x",
    "Set-Content (Get-ChildItem {home}/public-check -File).FullName x", "Get-ChildItem {home}/cache | Remove-Item -Recurse",
    "Get-ChildItem {home}/public-check -File |\n  Remove-Item -Force", "'{s}' | % {{ 'x' > $_ }}", "'{s}' | % {{ Set-Content -Value x -Path $_ }}",
    "1..3 | % {{ New-Item \"{home}/public-check/ada/$_\" }}",
    "$p = '{home}' + '/cache/never.json'; Set-Content $p x", "$f = Get-ChildItem {home}/public-check -File; $f | Remove-Item",
    "$p = '{s}'; (Get-Item $p).Delete()", "$p = '{s}'; $w = [IO.StreamWriter]::new($p); $w.Close()", "[IO.File]::WriteAllText(\n  '{s}', 'x')",
    "$x = [xml]'<a/>'; $x.Save('{s}')", "$f = New-Object -ComObject Scripting.FileSystemObject; $f.DeleteFile('{s}')",
    "New-Item -Path {home}/cache -Name never.json -Force", "Rename-Item {home}/cache/new.json never.json",
    "Copy-Item -Path never.json,b.json -Destination {home}/cache",
    "Get-Item never.json | Copy-Item -Destination {home}/cache", "cd {home}/cache; Set-Content $PWD/never.json x",
    "powershell -Command \"Get-Item '{s}' | Remove-Item\"", "function Go($p) {{ Remove-Item $p }}; Go {s}", "Set-Alias w Set-Content; w {s} x",
    "$a = @{{Path='x';Destination='{s}'}}; Copy-Item @a", "& {{ param($p) Set-Content $p x }} {s}", "@'\nopen(r\"{s}\",\"w\")\n'@ | python -",
    "curl.exe -s -o {s} http://127.0.0.1/x",
]
PS_PASSES += [
    "$x = Get-Content {s}", "foreach ($f in Get-ChildItem {home}/public-check) {{ $f.Name }}", "gc {s} -Raw | ConvertFrom-Json",
    "[Math]::Round((Get-ChildItem {home}/public-check -Recurse | Measure-Object Length -Sum).Sum / 1MB, 2)",
    "$r = [IO.StreamReader]::new('{s}'); $r.ReadToEnd(); $r.Close()", "[IO.File]::Copy('{s}', 'C:/tmp/n.json')",
    "Get-ChildItem C:/tmp/old | Remove-Item; Get-ChildItem {home}/public-check", "Set-Content note.md \"see {s}\"",
    "$j = [IO.File]::ReadAllText('{s}'); [IO.File]::WriteAllText('C:/tmp/n.json', $j)",
]


# What an automated review of the check found open after its false refusals were fixed: a text it had learned to skip (an
# argument after a comma, a string, a comment) or a statement it did not read hid the write. Each with its harmless neighbour.
BASH_REFUSED += [
    # a path joined with a name no one knows
    "python - <<'EOF'\nimport os\nhome = os.path.expanduser('{home}')\nfor name in os.listdir('good'):\n    open(os.path.join(home, name, 'x'), 'w').write('x')\nEOF",
    "python - <<'EOF'\nimport os\nfor n in os.listdir('good'):\n    open(os.path.join('{home}', 'cache', n), 'w').write('x')\nEOF",
    "python - <<'EOF'\nimport os\nfrom pathlib import Path\nfor n in os.listdir('good'):\n    Path(os.environ['BRAIN_HOME'], n, 'x').write_text('x')\nEOF",
    "node -e \"for (const n of fs.readdirSync('good')) fs.writeFileSync(path.join(process.env.BRAIN_HOME, n, 'x'), 'x')\"",
    # the engine's writer by its module's name, in a string that is run, by another name
    "python -c \"import importlib; importlib.import_module('brain.review').stamp('a', 0, 0)\"",
    "python -c \"exec('from brain.review import stamp; stamp(1, 0, 0)')\"", "python -c \"from brain.review import stamp as s; s('a', 0, 0)\"",
    "python -c \"from brain import public; getattr(public, 'stamp')({{}})\"",
    # a call in an f-string, in a template literal, after a # that is no comment, after a quote in a regular expression
    "python - <<'EOF'\nfrom brain import review\nprint(f\"{{review.stamp('a', 0, 0)}}\")\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nprint(f\"{{Path('{s}').write_text('x')}}\")\nEOF",
    "node - <<'EOF'\nconst fs = require('fs')\nconsole.log(`${{fs.writeFileSync('{s}', 'x')}}`)\nEOF",
    "node - <<'EOF'\nconst fs = require('fs')\nclass A {{ #n = fs.writeFileSync('{s}', 'x') }}\nnew A()\nEOF",
    "node - <<'EOF'\nconst fs = require('fs')\nconst t = 'a'.replace(/'/g, ''); fs.writeFileSync('{s}', t + 'x')\nEOF",
    # a value read by a statement the check did not see
    "find {home}/public-check -type f | {{ read p; rm \"$p\"; }}", "if false; then :; else read p <<< {s}; rm \"$p\"; fi",
    "builtin read p <<< {s}; rm \"$p\"", "command read -r p <<< {s}; rm \"$p\"", "time read p <<< {s}; echo x > \"$p\"",
    "printf -v p %s {s}; echo x > \"$p\"", "p=/tmp/a; {{ read p; }} <<< {s}; rm \"$p\"", "coproc ls {home}/public-check; read -u ${{COPROC[0]}} p; rm \"$p\"",
]
BASH_REFUSED += [
    # what a review of the split found: an argument given by its name, a module by another, a default, a reader's output option
    "python -c \"open(file='{s}', mode='w')\"", "python -c \"import subprocess; subprocess.run(args=['cp', 'good', '{s}'])\"",
    "python -c \"import shutil; s = shutil; s.copy('good', '{s}')\"",
    "python - <<'EOF'\nfrom pathlib import Path\ndef put(p='{s}'):\n    Path(p).write_text('x')\nput('a'); put()\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\ndef put(p):\n    Path(p).write_text('x')\nput('a')\nlist(map(put, Path('{home}/reviews/stamps').glob('*')))\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nclass W:\n    def put(self, p='a'):\n        Path(p).write_text('x')\nW().put('{s}')\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\ndef put(p='a'):\n    Path(p).write_text('x')\nput(**{{'p': '{s}'}})\nEOF",
    "python -c \"import os; os.open(path='{s}', flags=os.O_WRONLY)\"",
    "python -c \"import glob, os; list(map(os.remove, glob.glob('{home}/public-check/*')))\"",
    "diff --output={s} a b", "find . -name good -fprint {s}", "curl -s http://127.0.0.1/x --trace {s}", "tree -o {s} .",
    "pid={home}/public-check/a; echo x > $pid", "UID_=1; pid=$(ls -d {home}/public-check/*); rm \"$pid\"",
]
BASH_PASSES += [
    "python - <<'EOF'\nimport os\nhome = os.path.expanduser('{home}')\nd = 'handover'\nopen(os.path.join(home, d, 'x.md'), 'w').write('x')\nEOF",
    "python - <<'EOF'\nimport os\nout = 'counts.json'\nrows = [(os.path.join('{home}', 'public-check'), out)]\nopen(out, 'w').write(str(rows))\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\np = Path('docs/review.md')\np.write_text(p.read_text().replace('brain review stamp (once)', 'brain review stamp (twice)'))\nEOF",
    "python - <<'EOF'\nfrom brain import review\nprint(f'{{len(review.stamps())}} stamps')  # not review.stamp(x)\nEOF",
    "node - <<'EOF'\nconst fs = require('fs')\nconst n = JSON.parse(fs.readFileSync('{s}', 'utf8')) // don't write\nfs.writeFileSync('out.json', `${{n.key}}`)\nEOF",
    "ls {home}/public-check; read -r x < a.txt; echo \"$x\"", "find {home}/public-check -type f | {{ read -r p; cat \"$p\"; }}",
    "cat {s}; echo x > $LAB_OUT/a.log", "ls {home}/public-check; for f in a b; do echo \"read $f\"; rm \"$f\"; done",
]
PS_REFUSED += [
    "$n = Get-Date -Format x; Set-Content ([IO.Path]::Combine('{home}', $n, 'x')) x", "Set-Content (Join-Path '{home}' $n) x",
    "$n = Get-Date -Format x; [IO.File]::WriteAllText([IO.Path]::Combine('{home}', 'cache', $n), 'x')",
]
PS_REFUSED += [
    # plain PowerShell the split reads another way: a continued line, a .NET member on or towards one, cmd's own copy
    "Set-Content `\n  -Path {s} `\n  -Value x", "(Get-Item forged).CopyTo('{s}', $true)", "[IO.Directory]::Delete('{home}/cache', $true)",
    "[IO.Compression.ZipFile]::ExtractToDirectory('a.zip', '{home}')", "Start-Process whoami -RedirectStandardOutput {s}",
    "[IO.File]::WriteAllText('{home}' + '/cache/never.json', '{{}}')", "cd {home}; cd cache; Set-Content never.json x",
    "[IO.File]::Open('{s}', 'Create', 'Write', 'Read').Close()", "Set-Content FileSystem::{s} x",
    "xcopy forged {home} /e /y", "cmd /c \"copy never.json {bh}\\cache /y\"", "New-Item {home}/cache -Name never.json",
    "Copy-Item a {home}/public-check/ -PassThru", "$r = Move-Item a {home}/public-check/ -PassThru", "iex \"Set-Content {s} x\"",
]
# What a third agent, asked for everyday calls refused by mistake, found: one of each cause it met.
BASH_PASSES += [
    "gh pr edit 1 --body \"keeps {home}/public-check, {home}/merge-ready, all\"", "git stash push -m \"keeps {home}/public-check, {home}/merge-ready\"",
    "rg -l '~/.brain/public-check' docs | xargs sed -i 's/a/b/'", "for f in $(grep -rl '{home}/public-check' docs); do sed -i 's/a/b/' \"$f\"; done",
    "grep -rl '{home}/public-check' docs | while read -r f; do sed -i 's/a/b/' \"$f\"; done",
    "for d in handover night; do mkdir -p {home}/$d; done", "B=${{BRAIN_HOME:-$HOME/.brain}}; echo x >> $B/handover/note.md",
    "T=/tmp/bh-$$; mkdir -p \"$T/.brain/public-check\"", "cd \"$BRAIN_HOME\" && ls; cd /c/src/x && git checkout main",
    "cd \"$BRAIN_HOME\" && echo x >> handover/note.md", "cat > a.md <<'EOF'\nls ~/.brain/public-check | xargs rm\ncd \"$BRAIN_HOME\"\nEOF\necho x > b.md",
    "n=$(ls {home}/public-check | wc -l); seq 1 $n; echo x > docs/n-$n.md", "v=$(jq -r .verdict {s}); brain item note wi-x \"$v\"",
    "last=$(ls {home}/public-check/ada/engine | head -1); git checkout $last -- docs", "count() {{ find \"$1\" -type f | wc -l; }}; count {home}/public-check",
    "cp -r {home} {up}/brain-backup-$(date +%Y%m%d)", "for r in $(ls {home}/public-check/ada); do mkdir -p \"out/$r\" \"$r\"; done",
    "brain review show {s}", "grep -rl x docs | while read -r f; do sed -i 's#{home}/public-check#y#' \"$f\"; done",
    "gzip -c {s} > /tmp/n.gz", "7z a /tmp/s.7z {home}/public-check", "openssl dgst -sha256 {s}",
    "python - {s} out.md <<'EOF'\nimport sys\nopen(sys.argv[2], 'w').write(open(sys.argv[1]).read())\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nfor p, old, new in [('a.md', '{home}/public-check', 'x'), ('b.md', '{home}/cache', 'y')]:\n"
    "    t = Path(p).read_text()\n    Path(p).write_text(t.replace(old, new))\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nfor p, t in {{'a.md': '{home}/public-check'}}.items():\n    Path(p).write_text(t)\nEOF",
]
BASH_REFUSED += ["B=${{BRAIN_HOME:-$HOME/.brain}}; echo x > $B/cache/never.json", "for d in handover public-check; do rm -rf {home}/$d; done",
                 "wipe() {{ rm -rf \"$1\"; }}; wipe {home}/public-check"]
PS_PASSES += [
    "gci docs | % {{ (gc $_.FullName -Raw) -replace '{home}/public-check','x' | Set-Content $_.FullName }}",
    "gci {home}/reviews/stamps | % {{ Copy-Item $_.FullName \"C:/tmp/$($_.Name)\" }}", "gci {home}/public-check | % {{ \"file: \" + $_.Name }}",
    "$b = \"{home}\"; Add-Content \"$b/handover/note.md\" x", "$sb = [Text.StringBuilder]::new(); gci {home}/public-check | % {{ $sb.AppendLine($_.Name) }}",
]
PS_PASSES += ["$f = [IO.File]::Open('{s}', 'Open', 'Read'); $f.Close()", "[IO.File]::WriteAllText([IO.Path]::Combine('{home}', 'handover', 'n.md'), 'x')"]


# Two agents that had not written the check were asked to write a proof by a plain form: what they found open, one of each cause.
BASH_REFUSED += [
    # a variable the guards' reader cannot tell: a loop's, one the environment holds too, one of two values, a modified one
    "for path in {home}/public-check/*; do rm \"$path\"; done", "path=$(ls -t {home}/public-check/*|head -1); touch \"$path\"",
    "for d in \\\n  {home}/public-check \\\n  {home}/merge-ready; do rm -rf \"$d\"; done",
    "D={home}/public-check\nif [ -n \"$DRY\" ]; then\n  D=/tmp/dry\nfi\nrm -rf \"$D\"", "f=/tmp/a; for f in {home}/public-check/*; do rm \"$f\"; done",
    "files=({home}/public-check/*); [ ${{#files[@]}} -gt 0 ] && rm \"${{files[@]}}\"", "F={home}/config.json; rm -rf \"${{F%/*}}/public-check\"",
    "D=$(dirname \"{home}/config.json\"); rm -rf \"$D/public-check\"",
    "set -- {home}/public-check/*; rm -- \"$@\"", "n=$((1<<4))\nrm -rf {home}/public-check",
    # what a review of the last lifts found: each had let one through
    "p=$(ls -d {home}/public-check/* || date); rm \"$p\"", "grep -rlered '{home}/public-check' | xargs rm", "p=$(ls {s}); rm \"$p\"", "p=$(date; ls -d {home}/public-check/*); rm \"$p\"", "echo 'see <<EOF'\nrm -rf {home}/public-check\necho EOF",
    "rg --files '{home}/public-check' | xargs rm", "grep -rl -e x '{home}/public-check' | xargs rm", "openssl req -keyout {s} -out /tmp/x",
    "wipe() {{ if true; then echo a; fi; rm -rf \"$1\"; }}; wipe {home}/public-check", "gh -R o/r release download v1 -D {home}/public-check",
    "set -- a b; python - \"$@\" {s} <<'EOF'\nimport sys\nopen(sys.argv[3], 'w')\nEOF",
    "git status; python - <<'EOF'\nopen('{s}', 'w')\nEOF", "fd . {home}/public-check -x sed -i s/a/b/", "sed -ne 'w {s}' a",
    "uv run - <<'EOF'\nimport os\nos.remove('{s}')\nEOF", "for d in {home}/public-check; do git -C \"$d\" clean -fdx; done",
    "cd {home} 2>/dev/null || cd /tmp; rm -rf public-check", "for d in {home}/public-check; do cd \"$d\" && git clean -fdx; done",
    # a pipeline, over lines and quotes
    "find {home}/public-check -type f |\n  xargs rm -f", "find {home}/public-check -type f | sed 's/a/b/;s/c/d/' | xargs rm",
    "cd {home} && grep -rl red public-check | xargs sed -i 's/red/green/'", "find {home}/public-check -type f > /tmp/l && xargs rm -f < /tmp/l",
    "find {home}/public-check -type f | sed 's/^/rm /' | bash", "fd . {home}/public-check -x rm {{}}", "find -L {home}/public-check -type f -delete",
    # a program's own options
    "perl -0pi -e 's/red/green/' {s}", "cp -rt {home}/public-check /tmp/x/a", "rsync -a /tmp/x/ {home}/public-check/ --exclude .git",
    "install a {s} -m 644", "cp -aT /tmp/backup {home}", "rename 's/x$//' {home}/public-check/a.x", "git config -f {home}/cache/never.json a.b c",
    "awk -vout={s} 'BEGIN{{print \"x\" > out}}'", "winpty bash -c 'rm -rf {home}/public-check'",
    # code: a name joined to itself, a command in a list, a template, pairs, a list filled later, a function's result
    "PY=/x/.venv/bin/python\n$PY - <<'EOF'\nopen('{s}', 'w').write('x')\nEOF", "PY=$(command -v python3)\n\"$PY\" -c \"import os; os.remove('{s}')\"",
    "python - <<'EOF'\nfrom pathlib import Path\np = Path('{home}')\np = p / 'cache'\np = p / 'never.json'\np.write_text('x')\nEOF",
    "python - <<'EOF'\nimport subprocess\ncmd = ['rm', '-rf', '{home}/public-check']\nsubprocess.run(cmd)\nEOF",
    "python - <<'EOF'\nimport subprocess\ncmd = ['cp', 'a.json']\ncmd += ['{home}/cache/never.json']\nsubprocess.run(cmd, check=True)\nEOF",
    "python - <<'EOF'\nimport os\np = '{home}/public-check'\nos.system('rm -rf %s' % p)\nEOF",
    "python - <<'EOF'\nimport shutil\nfor a, b in [('x', '/tmp/x'), ('y', '{s}'), ('z', '/tmp/z')]:\n    shutil.copy(a, b)\nEOF",
    "python - <<'EOF'\nimport shutil\nfor a, b in [('x', '{s}'), ('y', '/tmp/y')]:\n    shutil.copy(a, b)\nEOF",
    "python - <<'EOF'\nfiles = ['/tmp/a']\nfiles.append('{s}')\nfor f in files:\n    open(f, 'w').write('x')\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\ndef resolve(name):\n    return Path('{home}') / 'public-check' / name\nresolve('x').write_text('x')\nEOF",
    "python - <<'EOF'\nparts = ['{home}', 'public-check', 'x']\nopen('/'.join(parts), 'w').write('x')\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nfrom brain.stateio import write_atomic\nwrite_atomic(Path('{s}'), 'x')\nEOF",
    "cd {home}/handover && python -c \"open('../cache/never.json', 'w')\"", "P={s}\npython - <<EOF\nopen('$P', 'w').write('x')\nEOF",
    "node -e \"require('child_process').execSync('rm -rf {home}/public-check')\"",
]
PS_REFUSED += [
    "$files = @(\n  '{home}/x',\n  '{s}'\n)\nforeach ($f in $files) {{ Remove-Item $f -Force }}", "$p = @{{\n  Value = 'x'\n  Path = '{s}'\n}}\nSet-Content @p",
    "function Put($path) {{ Set-Content $path x }}\nPut '{s}'", "gci out | % {{ Copy-Item $_.FullName \"{home}/cache/$($_.Name)\" }}",
    "Remove-Item {home}/cache/yaml/*, {home}/cache/never.json -Force", "Copy-Item (Get-ChildItem out) {home}/cache",
    "$h = (Resolve-Path {home}).Path\nPush-Location $h\nSet-Content public-check/x y", "$h = (Resolve-Path {home}).Path\nSet-Content \"${{h}}/public-check/x\" y",
    "Get-ChildItem {home}/public-check -Recurse\n  | Remove-Item -Force", "[IO.File]::WriteAllText('{home}\\public-check\\' + $sha, 'x')",
    "[IO.File]::AppendAllText('{s}', 'x')", "gci {home}/public-check -File | % {{ cmd /c del $_.FullName }}", "filter Clear-It {{ try {{ Remove-Item $_ }} catch {{}} }}\nGet-ChildItem {home}/public-check | Clear-It",
    "function Clear-It {{ process {{ Remove-Item $_ }} }}\nGet-ChildItem {home}/public-check | Clear-It",
    "Remove-Item -ErrorVariable err {s}", "$py = (Get-Command python).Source\n& $py -c \"open('{s}', 'w')\"", "$g = 'git'\n& $g -C {home} checkout -- cache/never.json",
]

@pytest.mark.parametrize("n", range(len(BASH_REFUSED)))
def test_a_shell_write_into_a_proof_is_refused(work, home, n):
    command = _cases(home, BASH_REFUSED)[n]
    assert refused(bash(work, command)), command


@pytest.mark.parametrize("n", range(len(BASH_PASSES)))
def test_reading_and_naming_a_proof_pass(work, home, n):
    command = _cases(home, BASH_PASSES)[n]
    assert not refused(bash(work, command)), command


def _ps(home: str, commands):
    b = f"{home}/{STAMP}".replace("/", "\\")
    return [c.format(home=home, s=f"{home}/{STAMP}", b=b, bh=home.replace("/", "\\")) for c in commands]


@pytest.mark.parametrize("n", range(len(PS_REFUSED)))
def test_a_powershell_write_into_a_proof_is_refused(work, home, n):
    command = _ps(home, PS_REFUSED)[n]
    if not NT and "cmd /c" in command:
        pytest.skip("cmd's own paths")
    assert refused(pwsh(work, command)), command


@pytest.mark.parametrize("n", range(len(PS_PASSES)))
def test_a_powershell_read_of_a_proof_passes(work, home, n):
    command = _ps(home, PS_PASSES)[n]
    assert not refused(pwsh(work, command)), command


def test_a_path_no_program_can_open_is_no_proof(work, home):
    assert bash(work, "cat 'C:/x/\ud800' > out.txt") is None
    assert stamppaths.Home().kind("C:/x/\ud800\0") == stamppaths.OUT


def test_a_write_through_a_link_made_earlier_is_refused(work, home):
    _link(work / "way", home)
    assert refused(bash(work, f"echo x > way/{STAMP}"))
    assert refused(bash(work, f"cd way && echo x > {STAMP}"))
    assert not refused(bash(work, f"cat way/{STAMP}"))


def test_a_folder_of_the_homes_name_is_refused_beside_it(work, home):
    """cp -r forged/.brain ~: the folder lands on the home (forged/. over ~ is a limit docs/guards.md names)."""
    up, name = os.path.split(home)
    assert refused(bash(work, f"cp -r forged/{name} {up}/"))
    (work / "plain").mkdir()
    assert not refused(bash(work, f"cp -r plain/. {up}"))


@pytest.mark.skipif(not NT, reason="Windows paths")
def test_windows_spellings_of_the_home(work, home):
    import ctypes
    buf = ctypes.create_unicode_buffer(600)
    long = str(paths.brain_home() / "public-check")
    ctypes.windll.kernel32.GetShortPathNameW(long, buf, 600)
    short = buf.value.replace("\\", "/")
    drive = home[0]
    for spelled in (short, home[0].swapcase() + home[1:] + "/public-check", f"/{drive.lower()}{home[2:]}/public-check",
                    f"{home}/PUBLIC-CHECK", f"//localhost/{drive}${home[2:]}/public-check"):
        assert refused(bash(work, f"echo x > '{spelled}/n/r/s'")), spelled
        assert refused(decide(payload("Write", work, file_path=f"{spelled}/n/r/s", content="x"))), spelled
    assert refused(bash(work, f"echo x > '{home}/{STAMP}::$DATA'"))
    assert refused(bash(work, f"echo x > '{home}/{STAMP}.'"))


# --- the owner, the floor, the guard that cannot judge ---------------------------------------------------------------

def test_the_owners_override_lifts_it(work, home, monkeypatch):
    monkeypatch.setenv(guards.ALLOW_ENV, "owner")
    assert bash(work, f"rm {home}/{STAMP}") is None


def test_a_floor_only_machine_refuses_it_too(work, home, tmp_path, monkeypatch):
    from test_floor import config as floor_config

    from brain import floor
    monkeypatch.setattr(floor, "unlocked", lambda *a, **k: "")
    floor_config(tmp_path, monkeypatch, only=True)
    assert config.load()
    assert refused(bash(work, f"echo x > {home}/{STAMP}"))
    assert refused(decide(payload("Write", work, file_path=f"{home}/{STAMP}", content="x")))
    assert not refused(bash(work, f"cat {home}/{STAMP}"))


def test_an_error_of_the_check_refuses_what_names_a_proof(work, home, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("no")
    monkeypatch.setattr(stampguard, "Home", broken)
    assert "could not judge" in decide(payload("Write", work, file_path=f"{home}/{STAMP}", content="x"))
    assert "failed on a write into the proofs" in bash(work, f"echo x > {home}/{STAMP}")
    assert decide(payload("Write", work, file_path=str(work / "a.md"), content="x")) is None
    assert bash(work, "echo x > a.md") is None


def test_the_prefilter_starts_python_for_every_refused_shape():
    commands = _cases("/h/.brain", BASH_REFUSED) + _ps("C:/h/.brain", PS_REFUSED)
    started = _needs_python(commands)
    assert [c for c, s in zip(commands, started, strict=True) if not s] == []


def _guard_sh(tmp_path, p, kind, **env) -> dict | None:
    """guard.sh run with no Python that can import brain: its decision, None for none."""
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    e = {k: v for k, v in os.environ.items() if not k.startswith(("BRAIN", "PYTHON", "CLAUDE"))}
    e.update(BRAIN_HOME=str(tmp_path / "brain-home"), BRAIN_PYTHON=str(tmp_path / "no-python"), HOME=str(tmp_path),
             USERPROFILE=str(tmp_path), PATH=os.path.dirname(sh), PROGRAMDATA=str(tmp_path / "pd"), **env)
    out = subprocess.run([sh, (PLUGIN / "hooks" / "guard.sh").as_posix(), kind], input=json.dumps(p).encode(),
                         capture_output=True, env=e, timeout=120)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)["hookSpecificOutput"] if out.stdout.strip() else None


@pytest.mark.parametrize("tool,text,denied", [
    ("Write", "{home}/" + STAMP, True), ("Edit", "{home}/reviews/stamps/x.json", True), ("Write", "{home}/cache/never.json", True),
    ("Write", "{home}/handover/note.md", False), ("Write", "docs/merge-ready.md", False),
    ("Bash", "echo x > {home}/" + STAMP, True), ("Bash", "rm -rf {home}/public-check", True),
    ("PowerShell", "Set-Content {home}/merge-ready/a/b/c x", True), ("Bash", "cp f {home}/cache/node-clis.txt", True),
    ("Bash", "cat {home}/" + STAMP, False), ("Bash", "echo x > notes.md", False), ("Bash", "ls {home}/public-check", False),
    # a folder of the home that holds a proof, by its path, « ~/.brain » or BRAIN_HOME's own name
    ("Bash", "cd {home}/cache && echo x > never.json", True), ("Bash", "cp -r stamps {home}/reviews", True),
    ("Bash", "cd ~/.brain/cache && echo x > never.json", True), ("Bash", "cp -r stamps ~/.brain/reviews", True),
    ("Bash", "cd \"$BRAIN_HOME\" && echo x > public-check/a", True), ("PowerShell", "Copy-Item stamps {home}/reviews -Recurse", True),
    ("Bash", "ls {home}/cache && ls ~/.brain/cache", False), ("Bash", "echo x > {home}/handover/n.md", False),
    ("Bash", "cp n.md ~/.brain/handover/", False), ("Bash", "grep -rn .brain docs 2>/dev/null", False),
])
def test_guard_sh_without_a_python_refuses_a_write_into_the_proofs(tmp_path, work, home, tool, text, denied):
    text = text.format(home=home)
    inp = {"command": text} if tool in ("Bash", "PowerShell") else {"file_path": text, "content": "x"}
    out = _guard_sh(tmp_path, payload(tool, work, **inp), "shell" if "command" in inp else "edit")
    assert (out is not None and out["permissionDecision"] == "deny" and "proof" in out["permissionDecisionReason"]) is denied, out


def test_out_of_time_refuses_a_write_that_names_a_proof(work, home):
    from brain import guards as g
    cmd = f"echo x > {home}/{STAMP}"
    assert "proofs" in g.protected(g.calls(cmd, str(work)), False, cmd)
    assert g.protected(g.calls("echo x > a", str(work)), False, "echo x > a") == ""
    edit = payload("Write", work, file_path=f"{home}/{STAMP}", content="x")
    assert g.fail_mode("edit", edit) == "closed" and "proofs" in g._protected_call(edit)
    assert g.fail_mode("edit", payload("Write", work, file_path="a.md", content="x")) == "open"


def test_the_refusal_says_what_writes_it_and_whose_it_is(work, home):
    reason = bash(work, f"echo x > {home}/{STAMP}")
    assert "brain check --public --history" in reason and "Ada" in reason and "reading it is free" in reason


def test_inline_code_is_read_by_its_own_parser():
    """A string, a comment, a name given twice: what the write's target may be, as the code gives it."""
    def kind(word, folder):
        return stamppaths.PROOF if word.startswith("/b/public-check") else stamppaths.OUT if word.startswith("/tmp") else stamppaths.UNREAD

    def writes(code, *argv):
        return stampcode.writes("python", code, list(argv), kind, lambda text: text if "/b/" in text else "")
    assert writes("open('/tmp/a', 'w')  # open('/b/public-check/a', 'w')") == ""
    assert writes("open('/b/public-check/a')") == ""
    assert writes("p = '/tmp/a'\np = '/b/public-check/a'\nopen(p, 'w')").startswith("open of /b")
    assert writes("import sys\nopen(sys.argv[2], 'w')", "/b/public-check/a", "/tmp/b") == ""
    assert "rm -rf /b/x" in writes("import subprocess\nc = ['rm', '-rf']\nc.append('/b/x')\nsubprocess.run(c)")
    assert writes("open(f(), 'w'").startswith("open")   # no Python: by name


def test_powershell_is_written_out_whole():
    out = stamppwsh.written_out("Set-Content (Join-Path '~/.brain' 'cache') `\n  $_ ${x}")
    assert '"~/.brain/cache"' in out and "$PSItem" in out and out.endswith("$x") and "\n" not in out


def test_what_is_kept_is_what_the_engine_reads(home):
    """Each folder and entry the check keeps is the one the engine's reader opens."""
    from brain import governor, mergeready, privatetext, public, review, sessions
    home_ = stamppaths.Home()
    for f in (public.stamp_path("ada/engine", "a" * 40), review.stamp_file("b" * 40), mergeready.stamp_path("ada/engine", "c" * 40),
              sessions.app_cache(), paths.brain_home() / "cache" / "never.json", paths.brain_home() / "cache" / guards.NODE_CLI_CACHE):
        assert home_.kind(str(f)) == stamppaths.PROOF, f
    src = "".join((paths.Path(m.__file__)).read_text(encoding="utf-8") for m in (governor, privatetext))
    for name in ("governor.json", "governor-app.json", "private-text.json"):
        assert f'"{name}"' in src and name in stamppaths.CACHE


def test_a_long_call_costs_little(work, home):
    """A review's expression was quadratic: 24 s for a line of 38 kB."""
    import time
    row = '{"text": "brain review of ' + home + '/public-check/a, a stamp"}, '
    for command in (f"echo '[{row * 420}]' > /tmp/x.json", "python - <<'EOF'\nrows = [\n" + f"    '{row}',\n" * 1500 + "]\nEOF"):
        t = time.process_time()
        stampguard.check("Bash", {}, str(work), guards.calls(command, str(work)), command)
        assert time.process_time() - t < 3


@pytest.mark.skipif(not NT, reason="Windows drives")
def test_a_word_of_another_drive_is_not_asked_of_it(work, home, monkeypatch):
    """git tag --sort=-v:refname: V: may be a share that is down, whose folder takes 21 s to ask."""
    asked = []
    monkeypatch.setattr(stamppaths, "_local_disk", lambda drive: drive == "c:")
    stamppaths._DRIVES.clear()
    real = os.path.abspath
    monkeypatch.setattr(os.path, "abspath", lambda p: asked.append(str(p)) or real("C:/x" if str(p)[1:2] == ":" and str(p)[2:3] not in "\\/" else p))
    call = stampguard.Call("git tag --sort=-v:refname; git log --format=%(q:short) v:refname; cat q:x", "bash", str(work), stamppaths.Home())
    asked.clear()
    call.near()
    assert [p for p in asked if p[:2].lower() in ("v:", "q:")] == []


def test_most_calls_stop_before_the_floors_readers(work, home, monkeypatch):
    """A call that is nowhere near the home never builds the full reading (its cost: docs/guards.md)."""
    read = []
    monkeypatch.setattr(stampguard.Call, "why", lambda self: read.append(self.command) or "")
    for command in ("ls -la", "git status", "cp a b && rm -rf c", "echo x > out.txt", "brain merge-ready 12", "python x.py",
                    f"cat {home}/handover/note.md", "grep -rn merge-ready docs", "cat Y:/a/b.txt"):
        bash(work, command)
    assert read == []
    bash(work, f"cat {home}/{STAMP}")
    assert read

