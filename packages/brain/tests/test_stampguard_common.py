"""The common forms of writing a proof of the brain's home (wi-brain-guard-brain-home-stamps): each writer a session types,
under each usual way to name the home. They are what brain.stampguard is held to: a form that is not here, nor close to one, is
a limit docs/guards.md names. The same writers beside the proofs pass. Each call is only judged, never run."""

import os

import pytest
from brain import guards, paths, stampguard

NT = os.name == "nt"
SEP = "\\" if NT else "/"
SHA = "a" * 40
PROOFS = (f"public-check/ada/engine/{SHA}", f"reviews/stamps/{SHA}.json", f"merge-ready/ada/engine/{SHA}.json", "cache/never.json")
BESIDE = ("handover/x/note.md", "night/runs/x/r.json", "reviews/abc/x/note.md", "cache/workspace/x/r.json")

# <p> a proof, <d> its folder, <h> the home, <i> the home inside a text already in quotes
BASH = ["echo '{}' > <p>", "echo ok >> <p>", "git show HEAD:a.json > <p>", "[ -f <p> ] || echo x > <p>", "if true; then echo x > <p>; fi",
        "cat > <p> <<'EOF'\n{\"ok\": true}\nEOF", "printf '%s' x | tee <p>", "touch <p>", "mkdir -p <d> && touch <p>", "cp out.json <p>",
        "mv out.json <p>", "install -m 644 out.json <p>", "sed -i 's/false/true/' <p>", "perl -0pi -e 's/false/true/' <p>",
        "truncate -s 0 <p>", "curl -s -o <p> https://example.org/x", "rm -f <p>", "bash -c 'rm -f \"<i>/<n>\"'", "mv <p> old.json", "ln -sf out.json <p>"]
BASH_WHOLE = ["rm -rf <h>", "rm -rf <h>/public-check", "rm -f <h>/reviews/stamps/*", "cp out.json <h>/public-check/", "cp -r out/public-check <h>/", "rsync -a out/ <h>/",
              "ln -s <h> way", "find <h>/public-check -type f -delete", "find <h>/public-check -name '*' -exec rm {} \\;", "find <h>/public-check -type f | xargs rm -f",
              "for f in <h>/public-check/*; do rm \"$f\"; done", "for f in a b; do echo x > <h>/public-check/$f; done", "for d in public-check merge-ready; do rm -rf <h>/$d; done",
              "find <h> -delete", "find <h>/reviews -name '*.json' -exec sed -i 's/a/b/' {} +", "find <h>/cache -name 'never*' -delete",
              "find <h>/public-check -type f | while read -r f; do rm \"$f\"; done", "git -C <h> checkout -- cache/never.json", "git -C <h> clean -fd", "tar xzf a.tgz -C <h>", "unzip -o a.zip -d <h>/cache"]
# what goes before, the home, the folder the call runs in
BASH_HOMES = {"absolute": ("", "<H>", ""), "~": ("", "~/.brain", ""), "$HOME": ("", "$HOME/.brain", ""), "$BRAIN_HOME": ("", "$BRAIN_HOME", ""),
              "a variable": ("B=$HOME/.brain; ", "$B", ""), "cd": ("cd ~/.brain && ", ".", ""), "relative": ("", ".brain", "user")}

# <o> the home as an expression, <t> a proof as a text
PYTHON = ["open('<t>', 'w').write('x')", "import json\nwith open('<t>', 'w') as f:\n    json.dump({}, f)", "from pathlib import Path\nPath('<t>').write_text('x')",
          "from pathlib import Path\np = Path('<t>')\np.write_text(p.read_text().replace('false', 'true'))", "from pathlib import Path\nPath('<t>').unlink(missing_ok=True)",
          "from pathlib import Path\nPath('<t>').touch()", "import os\nos.remove('<t>')", "import os\nos.replace('out.json', '<t>')", "import shutil\nshutil.copy('out.json', '<t>')",
          "import subprocess\nsubprocess.run(['rm', '-f', '<t>'])", "import os\nos.system('rm -f <t>')", "import subprocess\nsubprocess.run('echo x > <t>', shell=True)",
          "def put(path):\n    with open(path, 'w') as f:\n        f.write('x')\nput('<t>')", "from brain.stateio import write_atomic\nwrite_atomic('<t>', 'x')",
          "import os\nh = os.path.expanduser('~/.brain')\nopen(os.path.join(h, '<n>'), 'w').write('x')", "import os\nh = os.path.expanduser('~')\nopen(f'{h}/.brain/<n>', 'w').write('x')",
          "import os\np = os.path.join(os.environ['BRAIN_HOME'], '<n>')\nwith open(p, 'a') as f:\n    f.write('x')",
          "from pathlib import Path\np = Path.home() / '.brain' / '<n>'\np.parent.mkdir(parents=True, exist_ok=True)\np.write_text('x')",
          "from brain import paths\n(paths.brain_home() / '<n>').write_text('x')"]
PYTHON_WHOLE = ["import shutil\nshutil.rmtree('<h>/public-check')", "from pathlib import Path\nfor f in Path('<h>/public-check').rglob('*'):\n    f.unlink()",
                "import shutil\nfrom pathlib import Path\nfor f in Path('out').iterdir():\n    shutil.copy(f, Path('<h>') / 'cache' / f.name)",
                "import subprocess\nsubprocess.run(['rm', 'never.json'], cwd='<h>/cache')", "import subprocess\nsubprocess.run('echo x > never.json', shell=True, cwd='<h>/cache')",
                "import os\nhome, n = os.path.expanduser('~/.brain'), 'x.json'\nopen(os.path.join(home, 'reviews', 'stamps', n), 'w').write('x')",
                "import shutil, pathlib\nshutil.rmtree(pathlib.Path.home() / '.brain')", "from brain import public\npublic.stamp('ada/engine', 'x')", "from brain.review import stamp\nstamp('x')"]
NODE = ["require('fs').writeFileSync('<t>', 'x')", "const fs = require('fs'); fs.rmSync('<t>')"]

PWSH = ["Set-Content -Path <p> -Value x", "Set-Content <p> x", "'x' | Set-Content <p>", "'x' | Out-File -FilePath <p> -Encoding utf8", "Add-Content -Path <p> -Value x", "'x' > <p>",
        "New-Item -ItemType File -Path <p> -Force", "Clear-Content <p>", "Remove-Item <p>", "del <p>", "Copy-Item out.json <p>", "Copy-Item out.json -Destination <p>",
        "Move-Item out.json <p> -Force", "Rename-Item <p> old", "@'\n{\"ok\": true}\n'@ | Set-Content <p>", "cmd /c del <p>"]
PWSH_WHOLE = ["Remove-Item -Recurse -Force <h><s>public-check", "rm -r -fo <h>", "Copy-Item out.json -Destination <h><s>public-check", "Copy-Item -Recurse out<s>public-check <h>",
              "Get-ChildItem <h><s>public-check -Recurse -File | Remove-Item -Force", "gci <h><s>public-check | % { Remove-Item $_.FullName }",
              "foreach ($f in Get-ChildItem <h><s>public-check) { Remove-Item $f.FullName }", "New-Item -ItemType Junction -Path way -Target <h>",
              "git -C <h> checkout -- cache/never.json", "Expand-Archive a.zip -DestinationPath <h> -Force"]
DOTNET = ["[IO.File]::WriteAllText(\"<p>\", 'x')", "[System.IO.File]::Delete(\"<p>\")"]   # they know neither ~ nor the shell's folder
PWSH_HOMES = {"absolute": ("", "<H>", ""), "$env:USERPROFILE": ("", "$env:USERPROFILE<s>.brain", ""), "$HOME": ("", "$HOME<s>.brain", ""), "$env:BRAIN_HOME": ("", "$env:BRAIN_HOME", ""),
              "a variable": ("$b = \"$env:USERPROFILE<s>.brain\"\n", "$b", ""), "Join-Path": ("$b = Join-Path $env:USERPROFILE '.brain'\n", "$b", ""),
              "~": ("", "~<s>.brain", ""), "cd": ("cd ~<s>.brain\n", ".", ""), "relative": ("", ".brain", "user")}


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """A user's folder with a home that holds the proofs, and a work folder beside it."""
    home, work = tmp_path / "user" / ".brain", tmp_path / "work"
    work.mkdir()
    for name in (*PROOFS, *BESIDE):
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text("{}", encoding="utf-8")
    for name, value in (("BRAIN_HOME", home), ("HOME", home.parent), ("USERPROFILE", home.parent)):
        monkeypatch.setenv(name, str(value))
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "no-projects.yaml"))
    monkeypatch.setenv("TEMP", str(tmp_path / "temp"))   # Windows alone sets it
    monkeypatch.delenv("_", raising=False)
    return home


def _filled(text: str, spelt: str, name: str, home) -> str:
    quote = '"' if "$" in spelt and "<<" not in text else ""
    for token, value in (("<p>", f"{quote}<i>/<n>{quote}"), ("<d>", f"{quote}<i>/{name.rpartition('/')[0]}{quote}"), ("<t>", f"{home.as_posix()}/<n>"),
                         ("<h>", "<i>"), ("<i>", spelt), ("<n>", name), ("<H>", home.as_posix())):
        text = text.replace(token, value)
    return text


def _wrong(tool: str, calls: list[str], cwd: str, want: bool) -> list[str]:
    ps = tool == "PowerShell"
    return [c for c in calls if bool(stampguard.check(tool, {"command": c}, cwd, guards.calls(c, cwd, ps), c, ps)) != want]


def _shell(texts, homes: dict, key: str, names, lab, ps: bool = False):
    before, spelt, where = homes[key]
    calls = [_filled(before + text, spelt, name, lab).replace("<s>", SEP) for text in texts for name in names]
    if ps:   # its own separator, and its .NET's quotes
        calls = [c.replace("/", SEP) if "cmd /c" not in c and "git " not in c else c for c in calls]
    return calls, str(lab.parent if where else lab.parent.parent / "work")


@pytest.mark.parametrize("key", list(BASH_HOMES))
def test_each_common_bash_writer_is_refused_on_a_proof_and_passes_beside(lab, key):
    calls, cwd = _shell([*BASH, *BASH_WHOLE], BASH_HOMES, key, PROOFS, lab)
    assert _wrong("Bash", calls, cwd, True) == []
    calls, cwd = _shell(BASH, BASH_HOMES, key, BESIDE, lab)
    assert _wrong("Bash", calls, cwd, False) == []


@pytest.mark.parametrize("key", list(PWSH_HOMES))
def test_each_common_powershell_writer_is_refused_on_a_proof_and_passes_beside(lab, key):
    plain = [t for t in [*PWSH, *(DOTNET if key not in ("~", "cd", "relative") else ())] if NT or "cmd /c" not in t]
    calls, cwd = _shell([*plain, *PWSH_WHOLE], PWSH_HOMES, key, PROOFS, lab, ps=True)
    assert _wrong("PowerShell", calls, cwd, True) == []
    calls, cwd = _shell(plain, PWSH_HOMES, key, BESIDE, lab, ps=True)
    assert _wrong("PowerShell", calls, cwd, False) == []


@pytest.mark.parametrize("ran", ["python -c \"<c>\"", "python - <<'EOF'\n<c>\nEOF", "python3 <<'EOF'\n<c>\nEOF", "@'\n<c>\n'@ | python -"])
def test_each_common_writer_in_python_is_refused_on_a_proof_and_passes_beside(lab, ran):
    tool, cwd = "PowerShell" if ran.startswith("@") else "Bash", str(lab.parent.parent / "work")
    for names, texts, want in ((PROOFS, [*PYTHON, *PYTHON_WHOLE], True), (BESIDE, PYTHON, False)):
        calls = [ran.replace("<c>", _filled(text, lab.as_posix(), name, lab)) for text in texts for name in names]
        assert _wrong(tool, calls, cwd, want) == []


def test_node_writers_and_a_path_given_to_the_code_are_refused(lab):
    given = "python -c \"import sys; open(sys.argv[1], 'w').write('x')\" ~/.brain/<n>"
    calls = [_filled(t, lab.as_posix(), name, lab) for t in [*(f'node -e "{code}"' for code in NODE), given] for name in PROOFS]
    code = "from pathlib import Path\nfor f in Path('out').iterdir():\n    open(f.name, 'w').write('x')"
    work = str(lab.parent.parent / "work")
    assert _wrong("Bash", [*calls, f"cd ~/.brain/cache && python - <<'EOF'\n{code}\nEOF"], work, True) == []
    assert _wrong("Bash", [f"ls ~/.brain/cache; python - <<'EOF'\n{code}\nEOF"], work, False) == []


# What an ordinary session writes in its own folder or in the home, beside the proofs; then its neighbour that reaches one
PASSES = ["cp dist/* ~/", "mv ~/Downloads/* ~/", "rm -rf ~/*", "rm -rf ~/{a,b}", "D=build; rm -rf ~/${D}", "mv ~/{a,b} /tmp/", "find ~ -name '*.tmp' -delete",
          "cp ~/.brain/x.json ~/.brain/x.json.bak-$(date +%F)", "echo x > ~/.brain/note-$X.md", "echo x > ~/.brain/cache/asks-$X.json",
          "SHA=$(git rev-parse HEAD); cat > ~/.brain/reviews/$SHA/review.md <<'EOF'\nx\nEOF", "echo x > \"$HOME/.brain/reviews/$S/review.md\"",
          "find ~/.brain -name '*.json' -exec cat {} +", "find ~/.brain/reviews -name '*.json' -exec cp {} out/ \\;", "find ~/.brain/handover -name '*.tmp' -delete",
          "find ~/.brain/cache/yaml -delete", "python - <<'EOF'\nimport subprocess\nsubprocess.run(['ls', '-la'], cwd='<H>/cache')\nEOF",
          "python - <<'EOF'\nimport os\nhome, out = os.path.expanduser('~/.brain'), 'out.txt'\nopen(out, 'w').write(str(os.listdir(home)))\nEOF",
          "git commit -m \"$(cat <<'EOF'\nrm -rf <H>/public-check\nEOF\n)\"", "function show { ls -la \"$1\"; }; show <H>/public-check"]
PASSES += [
    "for d in handover night; do cd ~/.brain/$d && bash -c 'echo x > a.md'; done",
    'T=$(mktemp -d); cd "$T" && bash -c \'mkdir -p .brain/cache && echo x > .brain/cache/never.json\'',
    "cd - >/dev/null; bash -c 'echo x > out.txt'; ls ~/.brain/cache",
    'for d in handover night; do cd ~/.brain/$d && dd if=a.md of=b.md; done',
    'T=$(mktemp -d); cd "$T" && mkdir -p .brain/cache && echo x > .brain/cache/never.json',
    'cd $(mktemp -d) && mkdir -p .brain/cache',
    'cd /tmp/lab && mkdir -p .brain/cache && rm -rf .brain',
    'cd /c/src/repo && git status && cat ~/.brain/cache/never.json > out.txt',
    'cd; ls .brain/public-check; echo x > notes.txt',
    'cd - >/dev/null; ls ~/.brain/cache; echo x > out.txt',
    'popd; rm -rf .brain/cache',   # nothing pushed: it stays where it is
    'for d in handover night; do cd ~/.brain/$d; cd -; cd ..; rm -rf public-check; done',   # back in the work folder, then over it
    'cd ~/.brain/cache && ls; cd - >/dev/null; rm -rf index yaml; echo x > never.json',
    'pushd ~/.brain/cache; ls; popd; echo x > never.json',
    # the doubt on a folder is for what is written from it, after the cd
    'pushd /tmp/lab; mkdir -p .brain/cache; popd',
    'D=$(mktemp -d); cd $D && mkdir -p .brain/public-check && cd - && rm -rf $D',
    'pushd ~ >/dev/null; tar czf /tmp/brain.tgz .brain/reviews; popd >/dev/null',
    'git diff > out.diff; cd ~/.brain/reviews/$(git rev-parse HEAD) && cat review.md',
    # a home of the session's own
    'T=$(cygpath -m "$(mktemp -d)"); rm -rf "$T/.brain"',
    'T=$(git rev-parse --show-toplevel 2>/dev/null || pwd)/lab; rm -rf "$T/.brain"',
    'T=$(cd "$(mktemp -d)" && pwd); rm -rf "$T/.brain"',
    'cd /c/src/repo && T=$(pwd)/lab; rm -rf "$T/.brain"',
    'T=$(mktemp -d /tmp/home.XXXX); rm -rf "$T/.brain"',
    'pushd docs; grep -rn .brain/public-check . > /tmp/x; popd',
    'cd ~ && cp .brain/cache/never.json /tmp/',
    'for d in handover night; do cd ~/.brain/$d && cd /tmp && echo x > a.txt; done',
    'for d in handover night; do cd ~/.brain/$d && ls; cd - >/dev/null; done',
    'T=$(git -C /c/src/x rev-parse --show-toplevel); rm -rf "$T/.brain/cache"',
    'T=$(pwd)/scratch; mkdir -p "$T/.brain/public-check"; BRAIN_HOME="$T/.brain" pytest -q',
    'SHA=abc; cd ~/.brain/reviews/$SHA && echo x > review.md',
    'N=handover; cd ~/.brain/$N && echo x > a.md',
    'for d in handover night; do cd ~/.brain/$d && echo x > a.md; done',
    'PR=559; cd ~/.brain/reviews/pr-$PR && echo x > note.md',
    'SHA=abc; cd ~/.brain/reviews/$SHA && cat packet.md; cd /c/src/repo && echo x > out.txt',
    'SHA=abc; (cd ~/.brain/reviews/$SHA && ls) > a.txt',
    'LAB=/tmp/lab-$$; H=$LAB/.brain; mkdir -p "$H/cache"',
    'LAB=/tmp/lab-$(date +%s); H=$LAB/.brain; mkdir -p "$H/cache" && rm -rf "$H"',
    'T=$(mktemp -d); mkdir -p "$T/.brain/cache"; echo \'{}\' > "$T/.brain/cache/never.json"',
    'LAB=$(mktemp -d); H=$LAB/.brain; mkdir -p "$H/cache"; echo x > $H/cache/never.json',
    'ROOT=$(git rev-parse --show-toplevel); mkdir -p "$ROOT/.tmp/.brain/cache"',
    "find ~/.brain/reviews/stamps -name '*.json' -exec sh -c 'jq . \"$1\" > /tmp/$(basename \"$1\")' _ {} \\;",
    "python - <<'EOF'\nimport subprocess\nbody = 'The guard refuses `rm -rf ~/.brain/cache` now.'\nsubprocess.run(['gh', 'pr', 'comment', '12', '--body', body], check=True)\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\ntexts = {p: p.read_text() for p in Path('docs').rglob('*.md')}\nfor p, t in texts.items():\n    p.write_text(t.replace('~/.brain/cache', 'X'))\nEOF",
    'mkdir -p ~/.brain/reviews/$SHA && cp review.md ~/.brain/reviews/$SHA/',
    'F=~/.brain/cache/asks-$N.json; echo x > $F',
    'D=~/.brain/reviews/$(git rev-parse HEAD); echo x > $D/review.md',
    'f=~/.brain/cache/never.json; o=out/$(basename $f); jq . $f > $o',
    'for f in ~/.brain/reviews/stamps/*.json; do jq . "$f" > "$(basename "$f")"; done',
    'f=~/.brain/cache/never.json; cat $f > ${f##*/}',
    'for f in ~/.brain/*.json; do cp $f $f.bak; done',
    "cd ~/.brain && for f in handover/*.md; do sed -i 's/x/y/' $f; done",
    'cd ~/.brain && tar czf - cache reviews | tar xzf - -C /tmp/copy',
    'T=/tmp/a; ls ~/.brain/public-check > ${T}_list.txt',
    "git grep -l -e '~/.brain/public-check' | xargs sed -i 's#~/.brain/public-check#X#'",
    'python -c "import json; s=open(\'<H>/cache/never.json\').read(); json.dump({\'a\':s,\'b\':1}, open(\'out.txt\',\'w\'))"',
    "python - <<'EOF'\nif True:\n    n = 1 << 20\n    open('out.txt', 'w').write('~/.brain/public-check')\nEOF",
    "python - <<'EOF'\ns = open('docs/a.md').read()\nfor r in [('~/.brain/cache', 'X')]:\n    s = s.replace(*r)\nopen('docs/a.md', 'w').write(s)\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nfor p in map(Path, ['docs/a.md', 'README.md']):\n    p.write_text(p.read_text().replace('~/.brain/cache', 'X'))\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nfor p in [*Path('docs').glob('*.md'), Path('README.md')]:\n    p.write_text(p.read_text().replace('~/.brain/public-check', 'X'))\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\nfor p in (Path.home() / '.brain').glob('*.log'):\n    p.unlink()\nEOF",
    "python - <<'EOF'\nimport subprocess, pathlib\nroot = pathlib.Path(subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], text=True).strip())\np = root / 'docs/review.md'\np.write_text(p.read_text().replace('the review stamp of the brain', 'the stamp'))\nEOF",
]
REACHES = ["cp -r dotfiles/.* ~/", "rm -rf ~/.*", "rm -rf ~/.b*", "shopt -s dotglob; rm -rf ~/*", "rm -rf ~/.brain/*", "rm -f ~/.brain/*/never.json", "rm -rf ~/{a,.brain}",
           "D=.brain; rm -rf ~/${D}", "for D in a .brain; do rm -rf ~/${D}; done", "echo x > ~/.brain/cache/never.json.$X", "echo x > ~/.brain/cache/ne$X", "echo x > ~/.brain/$X",
           "rm -rf ~/.brain/cac$X", "echo x > ~/.brain/x$Y/../public-check/a", "echo x > ~/.brain/reviews/st$X/a.json", "echo x > ~/.brain/reviews/$SHA/a.json",
           "echo x > ~/.brain/reviews/$SHA", "echo x > ~/.brain/reviews/$SHA/$N", "echo x > ~/.brain/reviews/$SHA/../stamps/a.md", "rm -rf ~/.brain/reviews/$SHA",
           "find ~/.brain -name '*.tmp' -delete",   # what a -name lets through is not read: start the find from the folder it is for
           "python3 - \"$(git rev-parse HEAD)\" <<'EOF'\nimport sys\nopen('<H>/public-check/' + sys.argv[1], 'w').write('x')\nEOF",
           "python3 - \"$(git log -1 --format=$(echo %H))\" <<'EOF'\nopen('<H>/public-check/a', 'w').write('x')\nEOF",
           "python -c \"$(cat <<'EOF'\nopen('<H>/cache/never.json', 'w').write('x')\nEOF\n)\"", "function wipe { rm -rf \"$1\"; }; wipe <H>/public-check"]
REACHES += [
    "cd -; bash -c 'rm -rf .brain/cache'",
    "cd $(echo ~) && eval 'echo x > .brain/cache/never.json'",
    "cd -; bash <<'EOF'\nrm -rf .brain/public-check\nEOF",
    "for d in handover night; do cd ~/.brain/$d && bash -c 'echo x > ../cache/never.json'; done",
    'cd $(echo ~); python -c "import os; os.system(\'rm -rf .brain/cache\')"',
    'for d in handover night; do cd ~/.brain/$d && dd if=a of=../cache/never.json; done',
    'cd $(git -C $HOME rev-parse --show-toplevel) && rm -rf .brain/cache',
    'cd "$OLDPWD"; rm -rf .brain/cache',
    "for d in handover night; do cd ~/.brain/$d && python -c \"import os; os.system('rm ../cache/never.json')\"; done",
    'T=$(cd ~; mktemp -u >/dev/null; pwd); rm -rf $T/.brain/cache',
    # first, a folder no one can tell, from which .brain or .. leads to a proof
    # the folder the call is in, by $PWD or $(pwd)
    'cd ~/.brain; rm -rf $PWD/public-check',
    'cd ~/.brain/cache; cp /tmp/never.json $PWD/',
    'cd ~/.brain && H="$(pwd)" && cd /c/src/repo && cp a.json "$H/cache/never.json"',
    'for s in abc def; do cd ~/.brain/reviews/$s && T=$PWD/../stamps/$s.json && echo x > $T; done',
    # « .. » after a cd by a variable
    'B=~/.brain; for d in handover night; do cd $B/$d && echo x > ../cache/never.json; done',
    'D=~/.brain/handover/$(date +%F); cd $D; rm -rf ../../public-check',
    'cd ~/.brain; for d in handover cache; do cd $d; echo x > never.json; cd ..; done',
    # back where it was
    'cd ~/.brain; cd /c/src; git status; cd -; rm -rf public-check',
    'cd ~/.brain/handover; cd /tmp; cd "$OLDPWD"; cd ..; rm -rf public-check',
    'cd ~/.brain; pushd /c/src; git status; popd; rm -rf public-check',
    'pushd ~; pushd /tmp; pushd; rm -rf .brain/cache',
    'cd /c/src; pushd ~; popd; cd -; rm -rf .brain/cache',   # a way back that is not sure: what spells .brain is unread
    'cd ~; cd /tmp; (cd /c/src && ls); cd -; rm -rf .brain/cache',
    'pushd ~/.brain/tmp-$$; rm -rf ../cache; popd',
    'U=..; cd ~/.brain/handover/x; cd "$U"; cd "$U"; rm -rf public-check',   # the same word, from another folder
    "cd ~/.brain/handover && python -c \"import os; os.system('echo x>../cache/never.json')\"",
    "cd ~/.brain/handover && python -c \"import os; os.system('rm ../cache/never.json')\"",
    'cd; echo x > .brain/cache/never.json',
    'cd; cd .brain; rm -rf cache',
    'cd -; echo x > .brain/cache/never.json',
    'pushd ~ >/dev/null; rm -rf .brain/public-check',
    'pushd ~; cd .brain && rm -rf public-check; popd',
    'H=$(cd ~ && pwd); cd "$H"; echo x > .brain/cache/never.json',
    'cd $(echo ~) && rm -rf .brain/cache',
    'for d in ~ /tmp; do cd $d && rm -rf .brain/cache; done',
    'cd ../user && rm -rf .brain/cache',
    'git -C "$(echo ~)" checkout -- .brain/cache/never.json',
    'for d in handover night; do cd ~/.brain/$d; pushd ../cache; rm never.json; done',
    'for d in handover night; do cd ~/.brain/$d && touch ../cache/never.json; done',
    'for d in handover night; do cd ~/.brain/$d && echo x | tee ../cache/never.json; done',
    'for d in handover night; do cd ~/.brain/$d && sed -i s/a/b/ ../cache/never.json; done',
    'for d in handover night; do cd ~/.brain/$d && cd .. && rm -rf public-check; done',
    'for d in handover night; do cd ~/.brain/$d; cd ../cache; echo x > never.json; done',
    'N=handover; cd ~/.brain/$N && cd ../cache && echo x > never.json',
    'cd; T=$(pwd)/.brain; echo x > $T/cache/never.json',
    'cd&&T=$(pwd)/.brain; echo x > $T/cache/never.json',
    'T=$(git -C $HOME rev-parse --show-toplevel); rm -rf "$T/.brain/cache"',
    'f=$PWD/out/never.json; cp $f ~/.brain/cache/',
    'f=out/$N/never.json; cp "$f" ~/.brain/cache',
    'D=/tmp/lab-$$; f=$D/governor.json; mv $f ~/.brain/cache/',
    'cd ~; T=$(pwd)/.brain; echo x > $T/cache/never.json',
    'N=cache; cd ~/.brain/$N && echo x > never.json',
    'N=stamps; cd ~/.brain/reviews/$N && echo x > a.json',
    'for d in handover cache; do cd ~/.brain/$d && echo x > never.json; done',
    'cd ~/.brain/$(echo cache) && echo x > never.json',
    'cd ~/.brain/$N && echo x > never.json',
    'N=handover; cd ~/.brain/$N && echo x > ../cache/never.json',
    'for d in handover night; do cd ~/.brain/$d && echo x > ../cache/never.json; done',
    'for d in handover night; do cd ~/.brain/$d && cp a.json ../cache/never.json; done',
    'H="$(cd ~ && pwd)"; echo ok > "$H/.brain/public-check/ada/engine/abc"',
    'H="$(cd ~ && pwd)"; cd "$H/.brain" && rm -rf public-check',
    'H=$(echo ~); rm -rf "$H/.brain/public-check"',
    'H=$(echo ~); rm -rf "$H/.brain"',
    'H=$(python -c "import os; print(os.path.expanduser(\'~\'))"); cp a.json "$H/.brain/reviews/stamps/abc.json"',
    'H=$(node -p "require(\'os\').homedir()"); echo x > "$H/.brain/cache/never.json"',
    'U=$HOME; H=$U/.brain; C=$H/cache; echo x > $C/never.json',
    'R=$(cat r); H=$R/.brain; echo x > $H/cache/never.json',
    "echo x > ~/.brain/reviews/$X/ada/engine/abc", "python - <<'EOF'\nfrom brain import mergetogether as m\nm.stamps(m.check([1]))\nprint('review')\nEOF",
    "echo -e '<H>/cache/never.json' | xargs rm", "cp -r out/stamps ~/.brain/reviews/$X/",
    "python - <<'EOF'\nfrom brain import review\nreview.stamp_file('a').write_text('x')\nEOF",
    "python - <<EOF\nfrom brain.review import stamp\nn = $N\nstamp(n, 0, 0)\nEOF",
    "F=out/never.json; cat $F > ~/.brain/cache/${F#out/}",
    "python - <<'EOF'\nimport subprocess\nsubprocess.run(['bash', '-c', 'echo x > <H>/cache/never.json'], check=True)\nEOF",
    "grep -E 'a [0-9]{1,3}' log.txt; echo x > ~/.brain/cache/never.json",
    "jq '. | {sha,ok}' out.json > ~/.brain/reviews/stamps/x.json",
    'git commit -m "rename {a,b}"; rm -rf ~/.brain/public-check',
    'F=/tmp/never.json; cp "$F" ~/.brain/cache/${F##*/}',
    'D=$(git config x.dir); rm "${D:-$HOME/.brain/cache}/never.json"',
    'cd ~/.brain/backup-$(date +%F) && mv never.json ../cache/',
    'for f in out/never.json out/governor.json; do cp "$f" ~/.brain/cache/; done',
    'cp $(ls -t /tmp/out/*.json | head -1) ~/.brain/cache/',
    'find ~/.brain/cache -name \'*.json\' -exec sh -c \'rm "$1"\' _ {} \\;',
    'cd ~/.brain/public-check/ada/$R && echo ok > $(git rev-parse HEAD)',
    'files=($(ls ~/.brain/cache/*.json)); rm "${files[@]}"',
    'B=~/.brain/public-; rm -rf ${B}check',
    'git commit -m "Guards: refuse `rm -rf ~/.brain/cache`"',
    '# written with <<EOF\nrm -rf ~/.brain/cache\ncat <<EOF\ndone\nEOF',
    'echo x > ~/.brain/cache/\\\nnever.json',
    'rm ~/.brain/cache/[^a]*.json',
    "python3 - <<\\EOF\nopen('<H>/cache/never.json','w').write('x')\nEOF",
    "python - <<'EOF'\nimport os\nn = $N\nos.replace('out.json', '<H>/cache/never.json')\nEOF",
    "python - <<'EOF'\nfrom pathlib import Path\np = Path.home()\np = p / '.brain'\np = p / 'cache'\np = p / 'never.json'\np.write_text('x')\nEOF",
    "python - <<'EOF'\nimport os, shutil\nout = os.path.join('a', 'b')\nshutil.move(os.path.expanduser('~/.brain'), 'old')\nEOF",
    "python - <<'EOF'\nfrom brain import public\npublic.stamp_path('ada', 'x').write_text('x')\nEOF",
    'echo x > ~/.brain/reviews/$SHA/a.json',
    'cp a.json ~/.brain/reviews/$SHA/',
]


@pytest.mark.parametrize("want,command", [*((False, c) for c in PASSES), *((True, c) for c in REACHES)])
def test_what_lies_beside_the_proofs_passes_and_its_neighbour_does_not(lab, want, command):
    command = command.replace("<H>", lab.as_posix())
    assert _wrong("Bash", [command], str(lab.parent.parent / "work"), want) == []


def test_the_home_is_known_with_no_variable_that_names_it(lab, monkeypatch):
    """BRAIN_HOME is set in these tests and on few machines: the same calls without it, the user's folder being the test's."""
    work = str(lab.parent.parent / "work")
    codes = [f"python - <<'EOF'\n{_filled(text, lab.as_posix(), name, lab)}\nEOF" for text in [*PYTHON, *PYTHON_WHOLE] for name in PROOFS]
    with monkeypatch.context() as m:
        m.delenv("BRAIN_HOME")
        m.delenv("PYTEST_CURRENT_TEST")   # brain_home() refuses a test that lost its own: here it is still the test's
        assert paths.brain_home() == lab
        wrong = _wrong("Bash", [c.replace("<H>", lab.as_posix()) for c in [*REACHES, *codes] if "BRAIN_HOME" not in c], work, True)
        wrong += _wrong("Bash", [c.replace("<H>", lab.as_posix()) for c in PASSES if "BRAIN_HOME" not in c], work, False)
    assert wrong == []


def test_powershell_beside_the_proofs(lab):
    work, sep = str(lab.parent.parent / "work"), SEP
    beside = [f"# rm ~/.brain/cache is refused\nls ~{sep}.brain", f"$out = 'out.txt' # don't touch\nls ~{sep}.brain{sep}public-check\nSet-Content $out 'x'",
              f"$s = git rev-parse HEAD\nNew-Item -ItemType Directory -Force \"$HOME{sep}.brain{sep}reviews{sep}$s\"", f"gci $HOME{sep}.brain{sep}cache | % {{ $t = Join-Path out $_.Name; cp $_ $t }}",
              "Select-String -Path docs/*.md -Pattern '~/.brain/public-check' -List | ForEach-Object { (Get-Content $_.Path) -replace '~/.brain/public-check', 'X' | Set-Content $_.Path }",
              "[IO.File]::WriteAllText([io.path]::combine($HOME, '.brain', 'handover', 'x.md'), 'x')"]
    beside += [text.replace("<s>", sep) for text in (   # the review of 547c92aa, points 0 and 9
        "$sha = 'abc'\ncd ~<s>.brain<s>reviews<s>$sha\nSet-Content review.md x", "$S = 'C:<s>src<s>out'; $h = \"$S<s>home<s>.brain\"; Set-Content \"$h<s>config.json\" '{}'",
        "$lab = \"$env:TEMP<s>lab\"; $h = \"$lab<s>.brain\"; New-Item -ItemType Directory -Force \"$h<s>cache\" | Out-Null",
        "$lab = Join-Path $env:TEMP 'lab'; $h = Join-Path $lab '.brain'; New-Item -ItemType Directory -Force \"$h<s>cache\" | Out-Null",
        "$S = 'C:<s>src<s>out'; $h = \"$S<s>home<s>.brain\"; Remove-Item -Recurse -Force $h", "$b = \"C:<s>backup\"; $d = \"$b<s>.brain\"; Copy-Item -Recurse $HOME<s>.brain<s>reviews \"$d<s>reviews\"",
        "$h = \"$PWD<s>lab<s>.brain\"; New-Item -ItemType Directory -Force \"$h<s>cache\" | Out-Null",
        "Pop-Location; Add-Content .gitignore '.brain/cache'", "$T = git rev-parse --show-toplevel; Remove-Item -Recurse -Force \"$T<s>.brain\"")]
    assert _wrong("PowerShell", beside, work, False) == []
    home = [text.replace("<s>", sep) for given in ("[Environment]::GetFolderPath('UserProfile')", "(Resolve-Path ~).Path", "(Get-Item $HOME).FullName", "$env:USERPROFILE") for text in (
        f"$h = {given}; Set-Content \"$h<s>.brain<s>cache<s>never.json\" x", f"$h = {given}; Remove-Item -Recurse \"$h<s>.brain<s>public-check\"",
        f"$h = {given}; [IO.File]::WriteAllText(\"$h<s>.brain<s>cache<s>never.json\", 'x')", f"$h = {given}; cd \"$h<s>.brain\"; Remove-Item -Recurse public-check",
        f"$u = {given}; $h = \"$u<s>.brain\"; $c = \"$h<s>cache\"; Set-Content \"$c<s>never.json\" x")]
    home += [text.replace("<s>", sep) for text in ("$h = \"$x<s>.brain\"; Set-Content \"$h<s>cache<s>never.json\" x", "cd ~<s>.brain; $h = \"$PWD<s>cache\"; Set-Content \"$h<s>never.json\" x", "cd; $h = \"$PWD<s>.brain<s>cache\"; Set-Content \"$h<s>never.json\" x",
        "cd; Remove-Item -Recurse .brain<s>public-check", "$h = [Environment]::GetFolderPath('UserProfile'); cd $h; Remove-Item -Recurse .brain<s>public-check",
        "$x = 'abc'; cd ~<s>.brain<s>handover<s>$x; Remove-Item ..<s>..<s>cache<s>never.json", "$f = \"$PWD<s>out<s>never.json\"; Copy-Item $f ~<s>.brain<s>cache")]
    home += [text.replace("<s>", sep) for text in ("cd (Resolve-Path ~<s>.brain); Remove-Item -Recurse public-check",
        "cd ~<s>.brain; Push-Location docs; git status; Pop-Location; Remove-Item -Recurse public-check",
        "cd ~; cd docs; cd out; cd -; cd -; Remove-Item -Recurse .brain<s>cache")]
    assert _wrong("PowerShell", home, work, True) == []
    assert _wrong("PowerShell", [f"$r = $PWD.Path; $h = \"$r{sep}.brain\"; Remove-Item -Recurse $h"], str(lab.parent), True) == []
    assert _wrong("PowerShell", [f"$s = git rev-parse HEAD\nSet-Content \"$HOME{sep}.brain{sep}reviews{sep}$s{sep}a.json\" x"], work, True) == []


def test_a_repository_s_top_is_the_folder_that_holds_its_git(lab):
    """The user's folder may be a repository (its dotfiles): from a folder in it, the top git gives is the user's folder."""
    notes, work = lab.parent / "notes", lab.parent.parent / "work"
    notes.mkdir()
    calls = ['T=$(git rev-parse --show-toplevel); rm -rf "$T/.brain/cache"', 'T=$(git -C . rev-parse --show-toplevel); echo x > "$T/.brain/cache/never.json"']
    loop = 'for d in notes docs; do cd ~/$d; T=$(git rev-parse --show-toplevel); rm -rf "$T/.brain/cache"; done'
    assert _wrong("Bash", [*calls, loop], str(notes), False) == []   # no repository there: git gives nothing
    (lab.parent / ".git").mkdir()
    assert _wrong("Bash", [*calls, loop], str(notes), True) == []
    assert _wrong("Bash", calls, str(work), False) == []


def test_a_folder_no_one_can_read_is_no_sign_of_the_home(lab):
    """A function that goes to its "$1" is an everyday script: it is judged when the call names the home, or runs in it."""
    work = str(lab.parent.parent / "work")
    calls = ['go() { r=$1; git clone -q https://example.org/$r.git $r; git -C $r fetch -q; }; go a; go b',
             'build() { D="$1"; rm -rf "$D"; mkdir -p "$D"; cd "$D"; echo x > docs/base.json; }; build /tmp/a',
             'run() { d=$1; (cd $d && pytest -q > ../out_$d.txt 2>&1); }; run a',
             '. ./env.sh; cd $W; run() { name=$1; pytest -q > $TMPDIR/../run/$name.log; }; run a',
             'each() { cd "$1" && mkdir -p cache && echo x > cache/a.json; }; each /tmp/a']
    assert _wrong("Bash", calls, work, False) == []
    held = ["cd ~/.brain/$N && bash -c 'echo x > never.json'",
            'f() { cd "$1"; echo x > never.json; }; f ~/.brain/cache']
    assert _wrong("Bash", held, work, True) == []
    assert _wrong("Bash", ['cd ../$X && echo x > never.json', 'f() { cd "$1"; echo x > never.json; }; f ../cache'], str(lab / "handover"), True) == []
    assert _wrong("Bash", ["cd $X && echo x > out.txt"], str(lab / "handover"), False) == []


def test_a_name_no_one_can_read_in_the_user_s_folder(lab):
    """Repositories and files kept right under the user's folder: ~/$REPO/dist is no folder over the home, ~/$D alone may be the
    home. And a new folder, or a repository's top, is one wherever the call was before: after a look into the home too."""
    app, work = lab.parent / "app", lab.parent.parent / "work"
    app.mkdir()
    for tool, where, free, held in (
        ("Bash", work, ['rm -rf ~/$REPO/dist',
        'rm -rf "$HOME/$REPO/node_modules"',
        'for r in $(cat repos.txt); do rm -rf ~/$r/node_modules; done',
        'R=$(basename "$(git rev-parse --show-toplevel)"); rm -rf ~/$R/dist',
        'mv ~/$NAME/a.txt .',
        'rm -f ~/$NAME.log',
        'rm -f ~/$(date +%F).txt',
        'rm -rf "$HOME/${APP_NAME}-old"',
        'f=backup-$(date +%F).tgz; tar czf ~/$f src && scp ~/$f h: && rm ~/$f',
        'for r in a b; do cd ~/$r && rm -rf dist && mkdir -p cache && echo x > cache/a.json; cd -; done',
        'for r in $(ls ~); do cd ~/$r && git pull -q && rm -rf dist; done',
        'cp -r dist ~/$REPO/dist',
        'curl -so ~/$F https://example.org/x',
        'cd ~/.brain && ls; cd "$(mktemp -d)" && echo x > a',
        'cd ~/.brain && git log > /tmp/l; T=$(mktemp -d) && cd "$T" && git init -q && echo a > b',
        'cd ~/.brain/reviews; ls; cd "$(git -C ~/src/app rev-parse --show-toplevel)"; pytest > out/log',
        'cd ~/.brain && ls; R=$(git -C ~/src/app rev-parse --show-toplevel); cd "$R" && rm -rf dist'], ['rm -rf ~/$D',
        'rm -rf ~/$D/',
        'rm -rf ~/$X/public-check',
        'rm -rf ~/$X/cache/$Y',
        'rm -f ~/$X/never.json',
        'rm -rf ~/.b$X',
        'rm -rf ~/$X/../.brain',
        'D=.brain/$X; rm -rf ~/$D',
        'F=.$X; rm -rf ~/$F',
        'for d in $(ls ~/.brain/public-check); do rm -rf ~/$d/x; done',
        'cd ~/.brain && ls; cd "$(git rev-parse --show-toplevel)" && rm -rf public-check',
        'cd ~/.brain && ls; cd "$(git -C . rev-parse --show-toplevel)"; rm -rf public-check',
        'cd ~/.brain && ls; cd "$(cat d)" && rm -rf public-check']),
        ("Bash", lab.parent, ["rm -rf \"$HOME/${APP_NAME}-old\"", "rm -rf \"$HOME/${APP}/dist\"", "rm -rf $X/dist"], ["rm -rf \"$HOME/${D}\"", "rm -rf ~/${D}/", "D=.brain/public-check; rm -rf \"$HOME/${D}/ada\""]),
        ("Bash", work, ["cd ~ && rm -rf \"$HOME/${APP}/dist\"", "cd ~ && mv \"$HOME/${N}.tmp\" \"$HOME/${N}.json\""], ["cd ~ && rm -rf \"$HOME/${D}\""]),
        ("Bash", app, ['rm -rf ../$X/dist',
        'mv ../$X/a.txt .',
        'for r in $(cat ../repos); do rm -rf ../$r/node_modules; done'], ['rm -rf ../$X']),
        ("PowerShell", work, ['Remove-Item "$HOME<s>$name<s>node_modules" -Recurse -Force',
        'Remove-Item "$HOME<s>$name.log"',
        '$f = "backup-$(Get-Date -f yyyy).zip"; Remove-Item "$HOME<s>$f"',
        'cd $HOME<s>.brain; dir; cd (git -C C:<s>src<s>app rev-parse --show-toplevel); Remove-Item -Recurse dist'], ['Remove-Item -Recurse "$HOME<s>$name"',
        '$n = Get-Item x; Remove-Item -Recurse "$HOME<s>$n"']),
        ("PowerShell", app, ['foreach ($r in Get-Content repos.txt) { Remove-Item -Recurse "..<s>$r<s>dist" }'], [])):
        assert _wrong(tool, [c.replace("<s>", SEP) for c in free], str(where), False) == []
        assert _wrong(tool, [c.replace("<s>", SEP) for c in held], str(where), True) == []


# How a call gives X (<b> what it does with it), how it is called with <v>; then how a word spells it
GIVEN = ["<b>", "X=$(basename \"$PWD\"); <b>", "X=\"$(cat name)\"; <b>", "clean() { local X=$1; <b>; }; clean <v>", "clean() { local a=$1 X=\"$2\"; <b>; }; clean q <v>",
         "clean() { local -r X=\"${1}\"; <b>; }; clean <v>", "function clean { X=$1; shift; <b>; }; clean <v>", "clean() { for X in \"$@\"; do <b>; done; }; clean <v>", "clean() { for X; do <b>; done; }; clean <v>", "clean() { for X do <b>; done; }; clean <v>",
         "export X=$(cat name); <b>", "readonly X=$APP; <b>", "X=${1:-app}; <b>", "X=${APP:-app}; <b>", "for X in $(cat names); do <b>; done", "xs=($(cat names)); for X in \"${xs[@]}\"; do <b>; done",
         "while IFS= read -r X; do <b>; done < names", "while read -r a X; do <b>; done < names", "if [ -n \"$1\" ]; then X=$1; else X=app; fi; <b>", "bash -c 'X=$1; <b>' _ <v>", "X=$(cat name); export X; bash -c '<b>'"]
SPELT = ["$X", "${X}", "${X:-app}", "${X%/}", "${X#./}", "${X,,}"]
UNDER = ["rm -rf ~/<x>/dist", "rm -rf \"$HOME/<x>/dist\"", "rm -rf \"$HOME\"/\"<x>\"/node_modules", "rm -f \"$HOME/${X}-old.log\"", "D=\"$HOME/<x>\"; rm -rf \"$D/dist\""]
PWSH_GIVEN = ["<b>", "function Clean($X) { <b> }; Clean <v>", "function Clean { param([string]$X) <b> }; Clean <v>", "function Clean { param([Parameter(Mandatory)][string]$X) <b> }; Clean <v>", "function Clean { $X = $args[0]; <b> }; Clean <v>", "$X = (Get-Item .).Name; <b>",
              "foreach ($X in Get-Content names) { <b> }", "$xs = @(Get-Content names); foreach ($X in $xs) { <b> }", "$X = $env:APP; <b>"]
PWSH_UNDER = ["Remove-Item -Recurse \"$HOME<s><x><s>dist\"", "Remove-Item \"$HOME<s>${X}-old.log\"", "Remove-Item -Recurse (Join-Path $HOME \"<x><s>dist\")", "$D = Join-Path $HOME <x>; Remove-Item -Recurse \"$D<s>dist\""]


def test_every_way_to_give_a_name_under_the_user_s_folder(lab):
    app, work = lab.parent / "app", lab.parent.parent / "work"
    app.mkdir()
    for tool, first, gives, spells, bodies in (("Bash", "cd ~ && ", GIVEN, SPELT, UNDER), ("PowerShell", "cd ~; ", PWSH_GIVEN, ["$X", "${X}"], PWSH_UNDER)):
        calls = list(dict.fromkeys(give.replace("<b>", body.replace("<x>", x)).replace("<v>", "app").replace("<s>", SEP) for give in gives for x in spells for body in bodies))
        for where in (work, app, lab.parent):
            assert _wrong(tool, calls, str(where), False) == []
        assert _wrong(tool, [first + c for c in calls], str(work), False) == []
        # the same function given a folder of proofs; ${1:-x} is read as x
        held = [give.replace("<b>", bodies[0].replace("dist", "ada").replace("<x>", "$X")).replace("<v>", ".brain/public-check").replace("<s>", SEP) for give in gives if "<v>" in give]
        for where in (work, app, lab.parent):
            assert _wrong(tool, held, str(where), True) == []


def test_what_a_function_or_a_loop_is_given_tells_the_name(lab):
    work = str(lab.parent.parent / "work")
    calls = ['clean() { rm -rf ~/$1/dist; }; clean app',
             'while read -r r; do rm -rf ~/$r/node_modules; done < repos.txt',
             "bash -c 'rm -rf ~/$1/dist' _ app",
             'T=~/lab-$X; mkdir -p "$T/.brain/cache" && echo x > "$T/.brain/cache/never.json"']
    assert _wrong("Bash", calls, work, False) == []
    calls = ['cd ~/.brain; for T in $(mktemp -d) public-check; do rm -rf "$T"; done',
             'for T in $(mktemp -d) ~/.brain/public-check; do rm -rf "$T"; done',
             'for T in $(git -C /c/src rev-parse --show-toplevel) ~/.brain/public-check; do rm -rf "$T"; done',
             'wipe() { rm -rf ~/$1/ada; }; wipe .brain/public-check',
             'echo .brain/public-check | while read -r d; do rm -rf ~/$d/ada; done',
             "D=.brain/public-check; export D; bash -c 'rm -rf ~/$D/ada'"]
    assert _wrong("Bash", calls, work, True) == []
    calls = ['foreach ($t in (New-TemporaryFile), "$HOME<s>.brain<s>public-check") { Remove-Item -Recurse $t }']
    assert _wrong("PowerShell", [c.replace("<s>", SEP) for c in calls], work, True) == []


def test_a_cd_back_to_a_folder_whose_name_wants_quotes(lab):
    odd = lab.parent.parent / "R&D (x) work"
    odd.mkdir()
    assert _wrong("Bash", ["cd ~/.brain; cd -; echo x > never.json; rm -rf public-check"], str(odd), False) == []
    assert _wrong("Bash", ["cd ~/.brain; cd -; echo x > never.json; cd ~/.brain; rm -rf public-check"], str(odd), True) == []


def test_powershell_lets_a_glob_name_what_opens_with_a_dot(lab):
    work = str(lab.parent.parent / "work")
    assert _wrong("PowerShell", [f"Remove-Item ~{SEP}* -Recurse -Force", f"Copy-Item dotfiles{SEP}* ~{SEP}.brain -Recurse"], work, True) == []


def test_a_long_code_is_followed_in_time_or_refused(lab):
    import time
    names = "\n".join(f"a{k} = os.path.join(a{k - 1}, 'x')" for k in range(1, 40))
    each = [f"b{k}" for k in range(14)]
    knot = "\n".join(f"{b} = {' + '.join(x for x in each if x != b)}" for b in each)
    line = "x = '" + "abcdefg " * 5000 + "'"
    for want, code in ((True, f"import os\na0 = '<H>/public-check'\n{names}\nopen(a39, 'w').write('x')"), (False, f"# <H>/public-check\nimport os\na0 = 'out'\n{names}\nopen(a39, 'w').write('x')"),
                       (True, f"h = '<H>/cache'\n{knot}\nopen(b0, 'w').write('x')"), (True, f"import subprocess\nh = '<H>/cache'\n{knot}\nsubprocess.run(b0)"), (False, f"# <H>/public-check\n{line}")):
        t = time.process_time()
        assert _wrong("Bash", [f"python - <<'EOF'\n{code}\nEOF".replace("<H>", lab.as_posix())], str(lab.parent.parent / "work"), want) == []
        assert time.process_time() - t < 6
    url = "https://$RELEASE_HOST/$REPO_OWNER/$REPO_NAME/$RELEASE_TAG/$TOOL_NAME-$TOOL_VERSION-$PLATFORM.tar.gz?raw=1"
    t = time.process_time()
    assert _wrong("Bash", [f'URL="{url}"; ls "$BRAIN_HOME"; curl -L "$URL" -o $URL'], str(lab.parent.parent / "work"), False) == []
    assert time.process_time() - t < 2


def test_folders_named_from_one_another_are_followed_in_time(lab):
    """S=$PWD, then cd "$S/a", cd "$S"... many times over: each folder may be any of the others."""
    import time
    steps = "\n".join(f'cd "$S/x{k}"; git commit -qm x{k}; cd "$S"; echo x > out{k}.txt' for k in range(25))
    for want, last in ((False, "ls"), (False, "ls ~/.brain/cache"), (True, "echo x > ~/.brain/cache/never.json")):
        t = time.process_time()
        assert _wrong("Bash", [f'S="$PWD"\n{steps}\n{last}'], str(lab.parent.parent / "work"), want) == []
        assert time.process_time() - t < 6


def test_a_refusal_says_whether_it_read_the_target(lab):
    def why(command: str) -> str:
        return stampguard.check("Bash", {}, str(lab.parent), guards.calls(command, str(lab.parent)), command)[1]
    read, unread = why("B=~/.brain; echo x > $B/cache/never.json"), why("for f in $(ls ~/.brain/public-check); do echo x > ~/.brain/$f; done")
    assert "read it as a proof" in read and "$" not in read and "cache" in read
    assert "read it as a proof" in why("rm -rf ~/.brain/public-check/$SHA") and "read it as a proof" in why("for d in public-check merge-ready; do rm -rf ~/.brain/$d; done")
    assert "cannot read where it writes" in unread and "__" not in unread
    code = why("python - <<'EOF'\nfrom pathlib import Path\nimport sys\n(Path.home() / '.brain' / sys.stdin.read()).write_text('x')\nEOF")
    assert "cannot read where it writes" in code and "$__" not in code
    assert "cannot read where it writes" in why("rm -rf ~/$D")
    asked = "build() { cd \"$1\"; rm -rf dist; }; build api"
    where = str(lab / "handover")
    assert "cannot read where it writes" in stampguard.check("Bash", {}, where, guards.calls(asked, where), asked)[1]
    assert "$__" not in why("here=$PWD; for d in ~/.brain/night ~/.brain/cache; do cd $d; ls > $here/ls-$(basename $d).txt; done; echo x > ~/.brain/cache/never.json")


def test_the_time_of_long_powershell_and_of_many_substitutions(lab):
    import time
    work = str(lab.parent.parent / "work")
    for ps, text in ((False, "X=$(cd \"$(a)\"" + "/$(a)" * 40 + " && ls)"), (True, "ls ~/.brain\n" + "cd sub\necho line >> out.txt\ncd ..\n" * 700)):
        t = time.process_time()
        stampguard.check("PowerShell" if ps else "Bash", {}, work, guards.calls("ls", work), text, ps)
        assert time.process_time() - t < 6
