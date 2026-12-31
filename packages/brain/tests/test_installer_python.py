"""The Python install.ps1 builds the brain command's venv from (wi-brain-install-uv-python): the PATH's python, uv's,
the py launcher's list, each asked its version; one older than 3.10 or that does not run is said and passed over,
and the plan names the one it took and where it came from. Before, the first python on the PATH was taken whatever
its version, and a machine whose only recent Python was uv's stopped the installer.

The interpreters are stubs that answer the version probe; the installer runs whole, as a plan (never -Apply), on a PATH
that holds only them."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
INSTALLER = ROOT / "packages" / "brain" / "installer" / "install.ps1"
GUIDE = ROOT / "docs" / "install.md"
PS = shutil.which("powershell.exe") or shutil.which("pwsh")
WINDOWS = os.name == "nt"
needs_ps = pytest.mark.skipif(not PS, reason="no PowerShell to run install.ps1")


def stub(folder: Path, name: str, windows: str, posix: str) -> Path:
    """A program of ``folder``: a .cmd on Windows, a shell script elsewhere."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (f"{name}.cmd" if WINDOWS else name)
    path.write_text(f"@echo off\r\n{windows}\r\n" if WINDOWS else f"#!/bin/sh\n{posix}\n", encoding="utf-8", newline="")
    path.chmod(0o755)
    return path


def python(folder: Path, version: str, name: str = "python", venv: bool = True) -> Path:
    """An interpreter that answers the probe with ``version``; '' one that fails; without ``venv``, one that has no
    ensurepip (Debian's and Ubuntu's python3 without python3-venv)."""
    if not version:
        return stub(folder, name, "exit /b 3", "exit 3")
    said = f"echo {version.replace('.', ' ')}"
    if venv:
        return stub(folder, name, said, said)
    return stub(folder, name, f"echo %* | findstr ensurepip >nul && exit /b 1\r\n{said}",
                f'case "$*" in *ensurepip*) exit 1 ;; esac\n{said}')


def uv(folder: Path, answers: dict[str, Path]) -> Path:
    """A uv whose « python find ... REQUEST » prints the path of ``answers``; it fails on another request."""
    win = "\r\n".join([*(f'for %%a in (%*) do if "%%a"=="{r}" (echo {p}& exit /b 0)' for r, p in answers.items()),
                       "exit /b 2"])
    posix = "\n".join(['for last; do :; done', 'case "$last" in',
                       *(f"{r}) echo '{p}'; exit 0 ;;" for r, p in answers.items()), "esac", "exit 2"])
    return stub(folder, "uv", win, posix)


def plan(tmp_path: Path, *args: str, path: tuple[Path, ...] = ()) -> subprocess.CompletedProcess:
    """install.ps1's plan of the command alone (-Engine: no tag fetched), on an empty home and this PATH."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("BRAIN_")}
    system = [Path(os.environ["SystemRoot"]) / "System32"] if WINDOWS else []
    if WINDOWS:   # Windows PowerShell builds $HOME from these two: never the real home's uv
        env.update(zip(("HOMEDRIVE", "HOMEPATH"), os.path.splitdrive(home), strict=True))
    env.update(BRAIN_HOME=str(tmp_path / "brain-home"), USERPROFILE=str(home), HOME=str(home),
               PATH=os.pathsep.join(str(p) for p in (*path, *system)) or str(tmp_path / "none"))
    return subprocess.run([PS, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(INSTALLER),
                           "-Engine", str(tmp_path / "engine"), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120, cwd=home, env=env)


def picked(r: subprocess.CompletedProcess) -> str:
    assert r.returncode == 0, r.stdout + r.stderr
    return next(line for line in r.stdout.splitlines() if line.startswith("create   venv"))


def flat(r: subprocess.CompletedProcess) -> str:
    """The output without its line breaks: PowerShell wraps an error at the console's width."""
    return re.sub(r"\s+", " ", r.stdout + r.stderr)


@needs_ps
def test_the_paths_python_is_taken_first_and_named_with_its_version(tmp_path):
    exe = python(tmp_path / "bin", "3.13.1")
    uv(tmp_path / "uv", {"3": python(tmp_path / "managed", "3.14.0")})
    line = picked(plan(tmp_path, path=(tmp_path / "bin", tmp_path / "uv")))
    assert str(exe) in line and "3.13.1" in line and "PATH" in line, line


@needs_ps
def test_an_old_python_on_the_path_is_passed_over_for_uvs(tmp_path):
    old = python(tmp_path / "bin", "3.8.10")
    managed = python(tmp_path / "managed", "3.12.13")
    uv(tmp_path / "uv", {"3": managed})
    r = plan(tmp_path, path=(tmp_path / "bin", tmp_path / "uv"))
    line = picked(r)
    assert str(managed) in line and "3.12.13" in line and "uv" in line, line
    assert re.search(rf"skip +{re.escape(str(old))}.*3\.8\.10", r.stdout), r.stdout


@needs_ps
def test_a_python_that_cannot_make_a_venv_is_passed_over_for_uvs(tmp_path):
    """wi-brain-installer-python-without-venv: recent enough, it was taken, and -m venv failed."""
    bare = python(tmp_path / "bin", "3.12.3", "python3", venv=False)
    managed = python(tmp_path / "managed", "3.12.16")
    # uv too may name the bare one first (UV_PYTHON_PREFERENCE=system): it is asked again
    uv(tmp_path / "uv", {"3": bare, "3.12": managed})
    r = plan(tmp_path, path=(tmp_path / "bin", tmp_path / "uv"))
    assert str(managed) in picked(r), r.stdout
    assert re.search(rf"skip +{re.escape(str(bare))}.*3\.12\.3.*venv", r.stdout), r.stdout


@needs_ps
def test_a_python_without_venv_alone_or_given_stops_and_names_the_package(tmp_path):
    bare = python(tmp_path / "bin", "3.12.3", venv=False)
    for args in ((), ("-Python", str(bare))):
        r = plan(tmp_path, *args, path=(tmp_path / "bin",))
        assert r.returncode != 0 and "python3-venv" in flat(r) and "create   venv" not in r.stdout, flat(r)


@needs_ps
def test_a_later_python_on_the_path_is_found_behind_an_old_one(tmp_path):
    python(tmp_path / "first", "3.9.1")
    exe = python(tmp_path / "second", "3.11.4")
    assert str(exe) in picked(plan(tmp_path, path=(tmp_path / "first", tmp_path / "second")))


@needs_ps
def test_uvs_python_is_found_with_no_python_on_the_path(tmp_path):
    managed = python(tmp_path / "managed", "3.12.13")
    uv(tmp_path / "uv", {"3": managed})
    assert str(managed) in picked(plan(tmp_path, path=(tmp_path / "uv",)))


def functions(*names: str) -> str:
    text = INSTALLER.read_text(encoding="utf-8-sig")
    return "\n".join(re.search(rf"^function {name}\b.*?^}}", text, re.S | re.M).group(0) for name in names)


@needs_ps
@pytest.mark.skipif(not WINDOWS, reason="a console's old code page is Windows'")
@pytest.mark.parametrize("search, name, line", [("Get-UvPythons", "uv", "{}"),
                                                ("Get-LauncherPythons", "py", " -V:Astral/CPython3.12.13 {}")])
def test_a_python_under_an_accented_folder_is_read_whole(tmp_path, search, name, line):
    """uv and the py launcher write UTF-8 to a pipe; Windows PowerShell reads it in the console's code page (850 here)
    unless told, and the garbled path did not run."""
    exe = "D:\\Pythons\\H\u00e9l\u00e8ne\\python.exe"
    said = tmp_path / "said.txt"
    said.write_bytes((line.format(exe) + "\r\n").encode("utf-8"))
    program = stub(tmp_path / "bin", name, f'type "{said}"', "")
    script = (f"{functions('Read-Utf8', 'Get-PythonVersion', search)}\n"
              "[Console]::OutputEncoding = [Text.Encoding]::GetEncoding(850)\n"
              f"$found = @({search} '{program}')[0]\n"
              "$codes = $found.ToCharArray() | ForEach-Object { [int]$_ }\n"
              "\"$([Console]::OutputEncoding.CodePage) $($codes -join ' ')\"")
    r = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                       timeout=120)
    assert r.stdout.split() == ["850", *(str(ord(c)) for c in exe)], r.stdout + r.stderr   # the console's put back


@needs_ps
@pytest.mark.skipif(WINDOWS, reason="uv is uv.exe there, which no stub can be")
def test_uv_is_found_off_the_path_where_its_own_installer_puts_it(tmp_path):
    managed = python(tmp_path / "managed", "3.12.13")
    uv(tmp_path / "home" / ".local" / "bin", {"3": managed})   # a session opened before has no ~/.local/bin on its PATH
    assert str(managed) in picked(plan(tmp_path))


@needs_ps
def test_uv_whose_first_python_is_old_is_asked_for_a_later_one(tmp_path):
    managed = python(tmp_path / "managed", "3.11.9")
    uv(tmp_path / "uv", {"3": python(tmp_path / "old", "3.9.2"), "3.11": managed})
    assert str(managed) in picked(plan(tmp_path, path=(tmp_path / "uv",)))


@needs_ps
@pytest.mark.skipif(not WINDOWS, reason="the py launcher is Windows'")
def test_the_launchers_list_gives_uvs_registered_python(tmp_path):
    """py -3.12 does not start a Python uv registered (its tag is Astral/CPython3.12.13), but the launcher lists it."""
    managed = tmp_path / "with a space" / "python.exe"
    managed.parent.mkdir()
    managed.write_bytes(b"")
    other = tmp_path / "old" / "python.exe"
    listing = [f" -V:3.9 *        {other}", f" -V:Astral/CPython3.12.13 {managed}",
               "  *               C:\\venv\\python.exe",      # an active venv's line has no tag: left out
               " -3.8-64        C:\\Python38\\python.exe"]   # an older launcher's line
    stub(tmp_path / "bin", "py", "\r\n".join(f"echo {line}" for line in listing), "")
    func = functions("Read-Utf8", "Get-LauncherPythons")
    r = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command",
                        f"{func}\nGet-LauncherPythons '{tmp_path / 'bin' / 'py.cmd'}'"], capture_output=True, text=True,
                       timeout=120)
    assert r.stdout.splitlines() == [str(other), str(managed), "C:\\Python38\\python.exe"], r.stdout + r.stderr


@needs_ps
def test_none_recent_enough_stops_with_what_was_looked_at(tmp_path):
    old = python(tmp_path / "bin", "3.8.10")
    broken = python(tmp_path / "bin", "", "python3")
    r = plan(tmp_path, path=(tmp_path / "bin",))
    assert r.returncode != 0 and "Python 3.10 or later not found" in flat(r) and "uv python install" in flat(r), flat(r)
    assert str(old) in r.stdout and str(broken) in r.stdout, r.stdout   # said before the stop


@needs_ps
def test_the_python_given_is_checked_too(tmp_path):
    good = python(tmp_path / "good", "3.12.1")
    python(tmp_path / "bin", "3.13.1")
    line = picked(plan(tmp_path, "-Python", str(good), path=(tmp_path / "bin",)))
    assert str(good) in line and "-Python" in line, line
    for version, why in (("3.9.1", "3.9.1"), ("", "does not run")):
        bad = python(tmp_path / f"bad{version}", version)
        r = plan(tmp_path, "-Python", str(bad), path=(tmp_path / "bin",))
        assert r.returncode != 0 and why in flat(r) and "3.10 or later" in flat(r), flat(r)


def test_the_guide_names_uv_and_takes_no_python_by_the_launchers_default():
    guide = GUIDE.read_text(encoding="utf-8")
    need = guide[guide.index("### 1. What you need"):guide.index("### 2. The brain command")]
    assert "uv python install" in need and "py -3 " not in guide


# --- what the PowerShell scripts of this repo are written with ---

def _powershell_faults(raw: bytes) -> list[str]:
    """What Windows PowerShell 5.1 reads or does otherwise than the script says, by line: a character past ASCII in a
    file with no byte order mark (read in the ANSI code page), a .NET file call on a relative path (it resolves
    against the process's folder, not the shell's), a ConvertTo-Json with no -Depth (it cuts at 2, with a warning)."""
    bom, text, out = raw.startswith(b"\xef\xbb\xbf"), raw.decode("utf-8-sig"), []
    for n, line in enumerate(text.splitlines(), 1):
        if not bom and not line.isascii():
            out.append(f"{n}: not ASCII, and the file has no byte order mark")
        code = "" if line.lstrip().startswith("#") else line
        if re.search(r"\[(?:System\.)?IO\.(?:File|Directory)\]::\w+\(\s*['\"](?![A-Za-z]:|[\\/$])", code, re.I):
            out.append(f"{n}: a .NET file call on a relative path")
        if any("-depth" not in call.lower() for call in re.findall(r"ConvertTo-Json[^|;)}]*", code, re.I)):
            out.append(f"{n}: ConvertTo-Json without -Depth")
    return out


@pytest.mark.parametrize("line, fault", [
    ("Write-Host 'd\u00e9j\u00e0'", "not ASCII"),   # what \\u00e9 in an edit becomes
    ("$t = [IO.File]::ReadAllText('notes\\x.md')", "relative path"),
    ('[System.IO.File]::WriteAllText("out.json", $t)', "relative path"),
    ("$d | ConvertTo-Json | Set-Content $f", "without -Depth")])
def test_a_powershell_fault_is_found(line, fault):
    assert [fault in f for f in _powershell_faults(line.encode("utf-8"))] == [True]


def test_a_sound_powershell_line_has_no_fault():
    assert _powershell_faults("\ufeffWrite-Host 'd\u00e9j\u00e0'".encode("utf-8")) == []
    for line in ("[IO.File]::ReadAllText($path)", "[IO.File]::ReadAllText('C:\\x.md')",
                 '[IO.File]::ReadAllText("$root\\x.md")', "[IO.File]::Move((Join-Path $d 'a'), $b)",
                 "$t = ($data | ConvertTo-Json -Depth 32)", "# ConvertTo-Json cuts what is deep"):
        assert _powershell_faults(line.encode("utf-8")) == [], line


def test_the_powershell_scripts_have_none_of_these_faults():
    """Lessons les-brain-edit-unicode-escape-ps1, les-brain-dotnet-relative-path and
    les-brain-convertto-json-depth-truncates: none of the three stops a script, so only its reader sees them."""
    scripts = [f for f in ROOT.rglob("*.ps1") if not {".git", ".venv", "node_modules"} & set(f.parts)]
    assert INSTALLER in scripts
    found = {f.relative_to(ROOT).as_posix(): faults for f in scripts if (faults := _powershell_faults(f.read_bytes()))}
    assert not found


# --- an install cut before its end (wi-brain-installer-cut-venv) ---
def venv(tmp_path: Path, **packages: bool) -> Path:
    """The brain's venv with these packages, each whole (its RECORD written) or half written."""
    home = tmp_path / "brain-home" / "venv"
    exe = home / ("Scripts/python.exe" if WINDOWS else "bin/python")
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    site = home / ("Lib/site-packages" if WINDOWS else "lib/python3.12/site-packages")
    site.mkdir(parents=True)
    for name, whole in packages.items():
        info = site / f"{name}-1.0.dist-info"
        info.mkdir()
        (info / "METADATA").write_text(f"Name: {name}\n", encoding="utf-8")
        if whole:
            (info / "RECORD").write_text("", encoding="utf-8")
    return home


@needs_ps
@pytest.mark.parametrize("packages", [{}, {"pip": False}, {"pip": True, "pyyaml": False},
                                      {"pip": True, "brain": False}])
def test_a_venv_left_by_a_cut_install_is_rebuilt(tmp_path, packages):
    """It has its python, so it was taken as good, and pip failed at every later run."""
    home = venv(tmp_path, **packages)
    exe = python(tmp_path / "bin", "3.12.3")
    r = plan(tmp_path, path=(tmp_path / "bin",))
    assert r.returncode == 0, flat(r)
    line = next(x for x in r.stdout.splitlines() if x.startswith("rebuild  venv"))
    assert str(home) in line and str(exe) in line, line
    assert "same     venv" not in r.stdout and (home / "bin" / "python").exists() is not WINDOWS   # a plan: as it was


@needs_ps
@pytest.mark.parametrize("packages", [{"pip": True}, {"pip": True, "pyyaml": True}, {"brain": True},
                                      {"pip": True, "brain": True, "textual": False}])
def test_a_venv_whole_or_holding_the_engine_is_kept(tmp_path, packages):
    venv(tmp_path, **packages)
    python(tmp_path / "bin", "3.12.3")
    r = plan(tmp_path, path=(tmp_path / "bin",))
    assert "same     venv" in r.stdout and "rebuild " not in r.stdout, flat(r)


@needs_ps
@pytest.mark.skipif(WINDOWS, reason="a link needs a right there")
def test_a_venv_that_is_a_link_is_never_rebuilt(tmp_path):
    home = venv(tmp_path)
    home.rename(tmp_path / "slot")
    home.symlink_to(tmp_path / "slot", target_is_directory=True)
    python(tmp_path / "bin", "3.12.3")
    r = plan(tmp_path, path=(tmp_path / "bin",))
    assert "same     venv" in r.stdout and "rebuild " not in r.stdout, flat(r)
