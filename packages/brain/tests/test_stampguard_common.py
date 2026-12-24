"""The common forms of writing a proof of the brain's home (wi-brain-guard-brain-home-stamps): each writer a session types,
under each usual way to name the home. They are what brain.stampguard is held to: a form that is not here, nor close to one, is
a limit docs/guards.md names. The same writers beside the proofs pass. Each call is only judged, never run."""

import os

import pytest
from brain import guards, stampguard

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
