"""Is a newer engine out, and the owner's update to it (wi-brain-tui-update-check, ADR UPD-1 to UPD-3).

:func:`check` reads the engine's release tags (``vX.Y.Z``) from its public repo, ``config.json`` ``engine.repo``
(else the repo this package is published from), with ``git ls-remote --tags``: no token, no credential helper, no
prompt. The answer is kept 24 h in ``<BRAIN_HOME>/update.json``; offline, or when git fails, it says nothing new
(the last answer kept, else none). The cockpit runs it in a worker after its first paint, so the screen never waits
on it, and shows the answer in its title bar: ``brain 0.2.2 · 0.2.3 available``.

:func:`pinned` reads, with no network, how the installed engine stands to the brain's ``config.json`` ``engine.pin``
(behind once a pin PR merged and before the installer's ``-Apply``, equal, ahead) and the installer the brain declares
(``engine.installer``; the engine names none, and a brain from ``brain init`` has none, so ``brain update`` stays its
path). When the installed engine lags the pin and the brain declares its installer (:func:`applies`, ADR INST-1), the
title bar says so, ``brain 0.2.1 · pin v0.2.3: -Apply``, and the cockpit's ``u`` opens that installer's plan, then
``-Apply`` on the owner's yes, through a window that installs once the cockpit has exited (brain.handover, INST-2).

:func:`plan` is what ``brain update`` does: the version and the CHANGELOG sections since the installed one (read
from the tag), installing the tag into the brain's venv (``<BRAIN_HOME>/venv``, pip, the extras installed kept), the
launcher swapped in (``<BRAIN_HOME>/bin/brain.exe``, even while a brain runs: install.ps1's Set-Launcher), and for a
pinned brain (``config.json`` ``engine.pin``) the pin to move. Which way the pin moves depends on the brain
(COMPAT-5, spec-brain-data-compat):

- a brain that declares its own installer (``engine.installer``, say install.ps1) moves it by a reviewed PR:
  shown, never done here (``pin.move`` ``"pr"``);
- a brain that declares none (one from ``brain init``, the pilot's) has no review step: the plan writes the new tag
  into ``engine.pin``, commits ``config.json`` alone in the brain's repo, then runs ``brain sync`` with the new engine
  (``pin.move`` ``"write"``). The pin also moves alone, with no install, when the installed engine is already the
  latest tag and past the pin (an update made before this one). It never moves backwards, nor to or from a pin that
  is not a release tag, nor for an editable install; a ``config.json`` with changes not committed is left as it is.

Before an install, the plan verifies the tag (brain.tagsig, wi-brain-release-signing): ``git verify-tag`` against the
brain's ``allowed_signers`` (members.yaml's releaser role). pip installs the tag (brain.skew reads a release by its
tag), then the commits it recorded for brain and research-graph are compared with the verified one: a tag moved
between the check and the install is said. The plan says the verification either way; under config.json
``engine.verify_tags: true`` (the owner's opt-in, off by default) a tag not verified is refused.

The install goes by the engine's dependency lock (brain.depslock, wi-brain-dependency-lock, threat T27): the lock
files the tag carries (``packages/brain/locks``, read at the verified commit when the tag verified) are installed with
``pip install --require-hashes``, then the engine's two distributions from git with ``--no-deps --no-build-isolation``,
then ``pip check``. A tag before the first locked release carries none and is installed as before, said unlocked; from
that release on (``depslock.LOCKED_SINCE``) a tag without its lock, or a lock that cannot be read, is refused.

After the install, when config.json lists public repos, the new engine runs ``brain check --public --refresh``
(brain.public.refresh, wi-brain-public-stamp-refresh): each local checkout of a public repo is checked with its
history and stamped again, since the push guard refuses a stamp of another engine; one with uncommitted work is
skipped and named. Its findings are said, never an install failure.

The install is blue-green (brain.slots, wi-brain-update-blue-green): the tag goes into a slot of its own,
``<BRAIN_HOME>/venvs/vX.Y.Z``, beside the running one; its health gate runs there; only then ``<BRAIN_HOME>/venv``
(a link) and the launcher switch to it, and a watchdog switches them back when the new version does not answer
through them. A venv whose pyvenv.cfg names no base interpreter is updated in place, as before.

The plan also says the migrations this engine's ``brain migrate`` would apply on this machine (``migrations``:
brain.migrate, wi-brain-migrate), and after an install the line to run the new engine's ``brain migrate --plan``;
it applies none.

The versions before stay in their slots: ``brain update --to vX.Y.Z`` goes back to one (brain.goback).

:func:`apply` runs it: only from ``brain update --yes``, the terminal's yes or the cockpit's confirmation (which runs
``brain update --yes`` in a window), the owner's gesture; never from a Claude Code session's shell, never on its own.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, config, depslock, net, paths, tagsig

ENGINE_REPO = "RoJLD/brain"   # where this package is published (brain.init.ENGINE_REPO): the default engine.repo
CACHE = "update.json"         # <BRAIN_HOME>/update.json: the last tags read, and when
TTL_S = 24 * 3600.0           # UPD-1: one read a day at most
TIMEOUT_S = 15.0              # git ls-remote, and the CHANGELOG's read
STAMPS_TIMEOUT_S = 1800.0     # brain check --public --refresh: every public checkout's history, after an install
SERVICE = "git-remote:github.com"   # the tags' breaker (brain.net); brain update's refresh closes it first
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
CHANGELOG = "https://raw.githubusercontent.com/{repo}/{tag}/packages/brain/CHANGELOG.md"
CHANGELOG_PAGE = "https://github.com/{repo}/blob/{tag}/packages/brain/CHANGELOG.md"   # the same, for a reader
CHANGELOG_LINES = 60   # the plan shows a longer changelog by its digest
SECTION_RE = re.compile(r"^## (\d+\.\d+\.\d+)\b")
WINDOWS = os.name == "nt"


def version_of(tag: str) -> tuple[int, int, int] | None:
    """(X, Y, Z) of a release tag vX.Y.Z (or of X.Y.Z); None for anything else (a pre-release, a branch's tag)."""
    m = TAG_RE.match(tag if tag.startswith("v") else f"v{tag}")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def engine(root: Path | None = None) -> tuple[str, str | None]:
    """(repo, pin) of the brain's config.json engine: its repo (default :data:`ENGINE_REPO`) and its tag, or None
    when the brain pins none."""
    data = config.load(root).data.get("engine")
    data = data if isinstance(data, dict) else {}
    repo = data.get("repo") if isinstance(data.get("repo"), str) and data.get("repo") else ENGINE_REPO
    pin = data.get("pin") if isinstance(data.get("pin"), str) and data.get("pin") else None
    return repo, pin


def installer(root: Path | None = None) -> Path | None:
    """The brain's own installer, config.json ``engine.installer`` (a path from the brain's root): None when the brain
    declares none (a brain from brain init: brain update is its path) or the file is missing (brain config --check
    says so). The engine never names one itself (INST-1)."""
    cfg = config.load(root)
    data = cfg.data.get("engine")
    name = data.get("installer") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name:
        return None
    f = cfg.root / name
    return f if f.is_file() else None


def declared_installer(root: Path | None = None) -> str | None:
    """The installer config.json ``engine.installer`` names, whether or not the file exists: a brain that declares
    one keeps the reviewed pin PR even while the file is missing (brain config --check says so)."""
    data = config.load(root).data.get("engine")
    name = data.get("installer") if isinstance(data, dict) else None
    return name if isinstance(name, str) and name else None


def lag(installed: str, pin: str | None) -> str | None:
    """How the installed engine stands to the brain's pin: behind (a pin PR merged, the installer's -Apply not run
    yet), equal or ahead (a branch's engine, or brain update past the pin); None without a pin or a version."""
    mine, want = version_of(installed), version_of(pin or "")
    if not mine or not want:
        return None
    return "behind" if mine < want else "equal" if mine == want else "ahead"


def pinned(root: Path | None = None, installed: str = __version__) -> dict:
    """{pin, lag, installer, root}: the brain's pin, how the installed engine stands to it, its installer as
    config.json declares it (from the brain's root, None when it declares none or the file is missing) and that
    root. Local files only, no network; never raises."""
    try:
        _, pin = engine(root)
        inst, home = installer(root), config.load(root).root
    except Exception:  # a config that cannot be read never stops the cockpit
        pin, inst, home = None, None, None
    return {"pin": pin, "lag": lag(installed, pin), "installer": inst.relative_to(home).as_posix() if inst else None,
            "root": str(home) if home else None}


def remote_tags(repo: str, runner=subprocess.run) -> list[str]:
    """The release tags of github.com/<repo>, read with git ls-remote without a token: no credential helper, no
    prompt (a missing repo fails instead of asking). Raises OSError when git cannot read them."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:   # under GitHub's breaker (brain.net): a timeout skips the next reads for a window
        proc = net.call(SERVICE, lambda: runner(
            ["git", "-c", "credential.helper=", "ls-remote", "--tags", "--refs", f"https://github.com/{repo}.git"],
            capture_output=True, text=True, timeout=TIMEOUT_S, stdin=subprocess.DEVNULL, env=env), retries=0)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError(f"git ls-remote {repo}: {exc}") from exc
    if proc.returncode != 0:
        raise OSError(f"git ls-remote {repo}: exit {proc.returncode}")
    tags = [line.rsplit("refs/tags/", 1)[-1].strip() for line in (proc.stdout or "").splitlines() if "refs/tags/" in line]
    return sorted((t for t in tags if version_of(t)), key=version_of)


def cache_file() -> Path:
    return paths.brain_home() / CACHE


def _read_cache() -> dict:
    try:
        data = json.loads(cache_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_cache(data: dict) -> None:
    try:
        f = cache_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, f)
    except OSError:
        pass  # a cache that cannot be written only means the next opening reads the tags again


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch(iso: str | None) -> float | None:
    try:
        return datetime.strptime(str(iso), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def check(root: Path | None = None, *, refresh: bool = False, now: float | None = None, fetch=None,
          installed: str = __version__) -> dict:
    """Whether a newer engine is out: {installed, latest, newer, repo, pin, lag, installer, checked, source} (``lag``
    and ``installer``: :func:`pinned`). ``source`` says where
    ``latest`` comes from: cache (read less than 24 h ago), remote (read now), offline (the tags could not be read:
    the last answer kept, or none). Never raises: a failure is silent (UPD-1). ``refresh`` reads the tags even when
    the cache is fresh; ``fetch`` (tests) stands for :func:`remote_tags`."""
    now = time.time() if now is None else now
    try:
        repo, pin = engine(root)
    except Exception:  # a config that cannot be read never stops the check
        repo, pin = ENGINE_REPO, None
    cached = _read_cache()
    if cached.get("repo") != repo:
        cached = {}  # another engine's tags
    tags, checked, source = cached.get("tags"), cached.get("checked"), "cache"
    at = _epoch(checked)
    if refresh or at is None or not 0 <= now - at < TTL_S:
        if refresh:   # asked for (brain update): tried even when a background check timed out a minute ago
            net.ok(SERVICE)
        try:
            tags = (fetch or remote_tags)(repo)
            source, checked = "remote", _iso(now)
            _write_cache({"repo": repo, "checked": checked, "tags": list(tags)})
        except Exception:  # offline, git missing, the repo gone: silent
            source = "offline"
    versions = sorted((t for t in (tags or []) if isinstance(t, str) and version_of(t)), key=version_of)
    latest = versions[-1][1:] if versions else None
    mine = version_of(installed)
    newer = bool(latest and mine and version_of(latest) > mine)
    return {"installed": installed, "latest": latest, "newer": newer, "repo": repo, "checked": checked,
            "source": source, **pinned(root, installed), "pin": pin}


def applies(info: dict | None) -> bool:
    """Whether the brain's installer is the way to the engine it wants: the installed one lags the pin and the brain
    declares an installer (INST-1). Else brain update is, when a newer tag is out."""
    return bool(info and info.get("lag") == "behind" and info.get("installer"))


def title(info: dict | None, installed: str = __version__) -> str:
    """The cockpit's title: the installed version; the pin when the installed engine lags it and the brain's
    installer applies it (« brain 0.2.1 · pin v0.2.3: -Apply »); the newer tag when there is one past the pin."""
    parts = [f"brain {(info or {}).get('installed') or installed}"]
    if applies(info):
        parts.append(f"pin {info['pin']}: -Apply")
    if info and info.get("newer") and not (applies(info) and version_of(info["latest"]) <= version_of(info["pin"])):
        parts.append(f"{info['latest']} available")
    return " · ".join(parts)


# --- the plan ---

def venv_python() -> Path:
    """The interpreter of the brain's venv, <BRAIN_HOME>/venv (install.ps1's), else $BRAIN_PYTHON."""
    venv = paths.brain_home() / "venv"
    py = venv / ("Scripts/python.exe" if WINDOWS else "bin/python")
    if not py.is_file() and os.environ.get("BRAIN_PYTHON"):
        return Path(os.environ["BRAIN_PYTHON"]).expanduser()
    return py


def _site_packages(py: Path) -> list[Path]:
    venv = py.parent.parent
    return [venv / "Lib" / "site-packages", *sorted(venv.glob("lib/python3*/site-packages"))]


# an extra -> the packages that say it is installed (the meaning extra is installed by its lock alone: brain.meaning)
EXTRAS = {"tui": ("textual",), "terminal": ("pyte",), "meaning": ("onnxruntime", "tokenizers")}


def extras(py: Path) -> list[str]:
    """The extras installed in that venv, kept by the update: those whose packages (:data:`EXTRAS`) are all there."""
    sites = [d for d in _site_packages(py) if d.is_dir()]
    return [name for name, packages in EXTRAS.items()
            if all(any(any(d.glob(f"{p}-*.dist-info")) for d in sites) for p in packages)]


def spec(repo: str, tag: str, extra: list[str]) -> str:
    """The pip spec of the engine at a tag (or at the commit a verified tag names), as install.ps1 writes it
    (research-graph comes at the tag the engine's pyproject pins)."""
    name = f"brain[{','.join(extra)}]" if extra else "brain"
    return f"{name} @ git+https://github.com/{repo}.git@{tag}#subdirectory=packages/brain"


LATER = ("terminal", "meaning")   # the extras that came after the first locked release


def read_lock(repo: str, ref: str, groups: list[str]) -> dict[str, str] | None:
    """The lock files of ``groups`` at ``ref`` (brain.depslock.fetch; the tests' conftest makes it offline)."""
    return depslock.fetch(repo, ref, groups)


def lock(repo: str, tag: str, ref: str, extra: list[str], reader=None) -> dict:
    """How the install takes its dependencies (T27): {status, groups, files, ref, why}. ``locked``: the files read at
    ``ref``; ``unlocked``: the tag carries no lock and predates :data:`brain.depslock.LOCKED_SINCE`; ``refused``: a
    locked release without its lock, or a lock that cannot be read (``why``)."""
    groups = depslock.groups_for(extra)
    out = {"status": "unlocked", "groups": groups, "files": None, "ref": ref, "why": ""}
    try:
        while True:
            try:
                files = (reader or read_lock)(repo, ref, groups)
                break
            except depslock.Missing as exc:   # an older release (a rollback): without each extra it does not have
                if exc.group not in LATER or exc.group not in groups:
                    raise
                out["dropped"] = [*out.get("dropped", []), exc.group]
                groups = out["groups"] = [g for g in groups if g != exc.group]
    except Exception as exc:   # by design: the plan never raises; a locked release's lock unread refuses the install
        if depslock.required(tag):
            return {**out, "status": "refused", "why": f"its dependency lock could not be read ({exc})"}
        return {**out, "why": f"{tag} predates the dependency lock and its lock could not be read ({exc}): its "
                              "dependencies come from the index unchecked"}
    if files is None:
        if depslock.required(tag):
            return {**out, "status": "refused", "why": f"{tag} carries no dependency lock ({depslock.LOCKS})"}
        return {**out, "why": f"{tag} predates the dependency lock: its dependencies come from the index unchecked"}
    return {**out, "status": "locked", "files": files}


def lock_line(lk: dict | None) -> str:
    """The plan's line for the dependencies."""
    if not lk:
        return ""
    if lk["status"] == "locked":
        return (f"lock     dependencies by hash from {depslock.LOCKS} at {lk['ref'][:12]} ({', '.join(lk['groups'])}: "
                "pip --require-hashes), then the engine with --no-deps, then pip check"
                + (f"; without {', '.join(lk['dropped'])}, which that release does not have" if lk.get("dropped") else ""))
    return f"lock     {'refused' if lk['status'] == 'refused' else 'unlocked'}: {lk['why']}"


def install_steps(p: dict, python: str, folder: Path) -> list[list[str]]:
    """The pip commands of the plan's install into ``python``: the locked steps (its lock files written into
    ``folder``), else the one plain pip install of the spec, as before the lock."""
    lk = p.get("lock") or {}
    if lk.get("status") != "locked":
        return [[python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", p["spec"]]]
    files = []
    for group in lk["groups"]:
        f = folder / f"{group}.txt"
        f.write_text(lk["files"][group], encoding="utf-8")
        files.append(str(f))
    return depslock.steps(python, files, depslock.engine_specs(p["repo"], p["tag"], p.get("extras") or []))


def step_name(cmd: list[str], spec: str) -> str:
    """How a failed pip step is named: the plain install by its spec, as before the lock; a locked step by pip's
    arguments."""
    if cmd[-1] == spec:
        return f'pip install "{spec}"'
    return "pip " + " ".join(cmd[cmd.index("pip") + 1:] if "pip" in cmd else cmd)


def launcher(py: Path) -> tuple[Path, Path] | None:
    """(the venv's launcher, the copy on the PATH) on Windows, where the installer copies it into <BRAIN_HOME>/bin;
    None elsewhere (~/.local/bin/brain is a link to the venv's, which pip replaces in place)."""
    if not WINDOWS:
        return None
    return py.parent / "brain.exe", paths.brain_home() / "bin" / "brain.exe"


def changelog(repo: str, tag: str, since: str, opener=None) -> list[str] | None:
    """The CHANGELOG sections after ``since`` up to the tag's version, read from the tag on GitHub; None when it
    cannot be read."""
    from urllib.request import urlopen  # here: urllib.request costs ~50 ms to import

    try:
        with (opener or urlopen)(CHANGELOG.format(repo=repo, tag=tag), timeout=TIMEOUT_S) as resp:
            text = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return None
    return sections(text, since, tag[1:])


def sections(text: str, since: str, upto: str) -> list[str]:
    """The lines of the CHANGELOG's sections whose version is after ``since`` and at most ``upto``."""
    low, high = version_of(since), version_of(upto)
    out, keep = [], False
    for line in text.splitlines():
        m = SECTION_RE.match(line)
        if m:
            v = version_of(m.group(1))
            keep = bool(v and low and high and low < v <= high)
        elif line.startswith("## "):
            keep = False  # Unreleased, or another heading: not part of a release
        if keep:
            out.append(line)
    while out and not out[-1].strip():
        out.pop()
    return out


def digest(changes: list[str]) -> list[str]:
    """The CHANGELOG's sections as the plan shows them, so that its steps stay in sight: whole up to
    ``CHANGELOG_LINES`` lines; longer, each version's heading, its Upgrade entries (what the owner has to do) by their
    first line, and how many entries its other parts hold."""
    if len(changes) <= CHANGELOG_LINES:
        return changes
    out: list[str] = []
    part, count = "", 0

    def close() -> None:
        if part and part != "Upgrade" and count:
            out.append(f"{part}: {count} {'entry' if count == 1 else 'entries'}")

    for i, line in enumerate(changes):
        if line.startswith("## "):
            close()
            out += ["", line] if out else [line]
            part, count = "", 0
        elif line.startswith("### "):
            close()
            part, count = line[4:].strip(), 0
            if part == "Upgrade":
                out.append("Upgrade:")
        elif re.match(r"- |\d+\. ", line) or (line and not line[0].isspace() and not changes[i - 1].strip()):
            count += 1   # an entry, or a paragraph
            if part == "Upgrade":
                more = changes[i + 1:i + 2]
                out.append(line + (" …" if more and more[0].strip() and not re.match(r"- |\d+\. ", more[0]) else ""))
    close()
    return out


def plan(info: dict, root: Path | None = None, *, read_changelog=None, verify=None, read_lock=None) -> dict:
    """What brain update would do for ``info`` (:func:`check`): {installed, latest, tag, repo, changelog, python,
    spec, launcher, pin, signature, verify_tags, blocked}. ``blocked`` says why there is nothing to apply ('' when
    there is). ``signature`` is the tag's verification (brain.tagsig.verdict) when there is something to install:
    after the install the commits pip recorded are checked against it; one not verified is refused only under config.json
    engine.verify_tags. ``verify`` (tests) stands for brain.tagsig.verify. ``lock`` is how the dependencies install
    (:func:`lock`; ``read_lock``, tests, stands for :func:`read_lock`): a refused one blocks the install."""
    installed, latest, repo = info["installed"], info.get("latest"), info["repo"]
    py = venv_python()
    out = {"installed": installed, "latest": latest, "tag": f"v{latest}" if latest else None, "repo": repo,
           "checked": info.get("checked"), "source": info.get("source"), "changelog": None, "python": str(py),
           "spec": None, "launcher": None, "pin": None, "signature": None, "verify_tags": False, "blocked": "",
           "stamps": None, "slot": None, "base": None, "root": None, "migrations": pending_migrations(root),
           "lock": None, "extras": []}
    target = f"v{latest}" if info.get("newer") else f"v{installed}"
    pin = info.get("pin")
    editable = paths.installed_checkout()
    if pin and pin != target:
        cfg = config.load(root)
        out["pin"] = {"file": str(cfg.file) if cfg.file else config.FILE, "from": pin, "to": target,
                      "move": _pin_move(cfg, pin, target, latest, editable, py, bool(info.get("newer")))}
    if not latest:
        out["blocked"] = f"the tags of {repo} could not be read (offline?)"
        return out
    if not info.get("newer"):
        out["blocked"] = f"brain {installed} is the latest"
        return out
    out["changelog"] = (read_changelog or changelog)(repo, out["tag"], installed)
    if editable:
        out["blocked"] = f"brain is installed editable from {editable}: update that checkout (git pull) instead"
        return out
    if not py.is_file():
        out["blocked"] = (f"no brain venv at {py.parent.parent}: install the engine first (installer/install.ps1, "
                          "docs/install.md)")
        return out
    sig = _verified(root, repo, out["tag"], verify)
    out["signature"], out["verify_tags"] = sig, tagsig.required(root)
    if sig["status"] != tagsig.VERIFIED and out["verify_tags"]:
        out["blocked"] = f"refused: {tagsig.line(sig, True)}"
        out["pin"] = None   # never moved to a tag refused
        return out
    if _plan_lock(out, py, sig, read_lock):
        return out
    out["spec"] = spec(repo, out["tag"], out["extras"])
    pair = launcher(py)
    out["launcher"] = [str(pair[0]), str(pair[1])] if pair else None
    out["stamps"] = stamps_root(root)
    _plan_slot(out, py, root)
    return out


def pending_migrations(root: Path | None = None) -> list[dict]:
    """The steps this engine's ``brain migrate`` would apply here, read-only (brain.migrate, wi-brain-migrate):
    [{format, file, from, to}], one per file; [] when none, or when they cannot be read (never an update's failure)."""
    try:
        from . import migrate
        return [{"format": e.format, "file": str(e.file), "from": e.v, "to": e.steps[-1].to}
                for e in migrate.pending(root)]
    except Exception:   # a line of the plan, never a reason for the update to fail
        return []


def _plan_lock(out: dict, py: Path, sig: dict, read_lock) -> bool:
    """The plan's dependency lock (T27): the extras kept, the lock read at the commit the verified tag names (else at
    the tag); True when it refuses the install (the plan blocked, its pin left)."""
    out["extras"] = extras(py)
    ref = sig["commit"] if sig.get("status") == tagsig.VERIFIED and sig.get("commit") else out["tag"]
    out["lock"] = lock(out["repo"], out["tag"], ref, out["extras"], read_lock)
    out["extras"] = [e for e in out["extras"] if e not in out["lock"].get("dropped", ())]
    if out["lock"]["status"] != "refused":
        return False
    out["blocked"] = f"refused: {out['lock']['why']} (T27)"
    out["pin"] = None   # never moved to a tag refused
    return True


def _plan_slot(out: dict, py: Path, root: Path | None) -> None:
    """The blue-green install (brain.slots, wi-brain-update-blue-green): the new version's slot beside the active
    one, made from the interpreter the active venv was made from; without one (a venv whose pyvenv.cfg names none),
    the install goes in place as before (``slot`` None)."""
    from . import slots

    if py != slots.python_of(slots.active_path()):   # $BRAIN_PYTHON, not <BRAIN_HOME>/venv: in place, as before
        return
    base = slots.base_python(py.parent.parent)
    if base is None:
        return
    dest = slots.slot(out["tag"])
    out["slot"], out["base"] = str(dest), str(base)
    cfg = config.load(root)
    out["root"] = str(cfg.root) if cfg.file else None


def stamps_root(root: Path | None) -> str | None:
    """The brain's root when its config.json lists public repos (wi-brain-public-stamp-refresh): after the install,
    the new engine re-checks their local checkouts (brain check --public --refresh), so that no stamp of the old engine
    is left for the push guard to refuse; None otherwise."""
    from . import public

    cfg = config.load(root)   # never raises: an unreadable config.json is a Config with an error and no data
    return str(cfg.root) if cfg.root and public.public_repos(cfg) else None


def _verified(root: Path | None, repo: str, tag: str, verify) -> dict:
    """The tag's verification; never raises (a failure is a verdict that says why)."""
    try:
        return (verify or tagsig.verify)(root, repo, tag)
    except Exception as exc:   # by design: the cockpit's plan never raises; the verdict says unverifiable and why
        return tagsig.verdict(tagsig.UNVERIFIABLE, tag, why=f"{type(exc).__name__}: {exc}")


def _pin_move(cfg, pin: str, target: str, latest: str | None, editable, py: Path, newer: bool) -> str:
    """How the plan moves the pin (COMPAT-5): "write" (written, committed, then brain sync) for a brain that declares
    no installer, forwards to the latest release tag, installed into the brain's venv; "pr" (shown: a reviewed PR,
    or by hand) otherwise."""
    if cfg.file is None or cfg.error or declared_installer(cfg.root) or config.unexpected(cfg):
        return "pr"
    have, want = version_of(pin), version_of(target)
    if not have or not want or want <= have or target != f"v{latest}" or editable or not py.is_file():
        return "pr"
    if not newer and venv_version(py) != latest:
        return "pr"   # the pin alone: only to the engine the brain's venv runs, whatever engine runs this command
    return "write"


def venv_version(py: Path) -> str | None:
    """The version of brain installed in that venv (its brain-X.Y.Z.dist-info), None when there is none or several."""
    found = {d.name[len("brain-"):-len(".dist-info")] for sp in _site_packages(py) if sp.is_dir()
             for d in sp.glob("brain-*.dist-info")}
    return found.pop() if len(found) == 1 else None


def pin_writes(p: dict) -> bool:
    """Whether the plan writes and commits the pin itself (a brain without an installer of its own)."""
    return bool(p.get("pin") and p["pin"].get("move") == "write")


def runs(p: dict) -> bool:
    """Whether the plan has anything to run on the owner's yes: an install, or the pin alone."""
    return bool(p.get("spec") or pin_writes(p))


def lines(p: dict) -> list[str]:
    """The plan in text: what brain update --check prints and the cockpit's confirmation shows."""
    when = f", checked {p['checked'].replace('T', ' ').rstrip('Z')} UTC" if p.get("checked") else ""
    off = " (offline: the last answer)" if p.get("source") == "offline" and p.get("latest") else ""
    newer = bool(p.get("latest") and version_of(p["latest"]) > (version_of(p["installed"]) or (0, 0, 0)))
    if not p.get("latest"):
        out = [f"brain {p['installed']}: the tags of {p['repo']} could not be read (offline?); nothing to update"]
    elif not newer:
        out = [f"brain {p['installed']} is up to date (the latest tag of {p['repo']} is v{p['latest']}{when}{off})"]
    else:
        out = [f"brain {p['installed']} installed; {p['tag']} is the latest tag of {p['repo']}{when}{off}"]
        if p.get("changelog") is not None:
            out += ["", f"What changes (CHANGELOG since {p['installed']}):"]
            short = digest(p["changelog"])
            out += [f"  {line}" if line else "" for line in short] or ["  (no section for these versions)"]
            if short != p["changelog"]:
                out += ["", f"  In full: {CHANGELOG_PAGE.format(repo=p['repo'], tag=p['tag'])}"]
        else:
            out += ["", f"What changes: the CHANGELOG at {p['tag']} could not be read"]
    steps = []
    if p.get("signature") and p.get("spec"):
        steps.append(f"verify   {tagsig.line(p['signature'], bool(p.get('verify_tags')))}")
    if p.get("spec") and lock_line(p.get("lock")):
        steps.append(lock_line(p["lock"]))
    if p.get("spec") and p.get("slot"):
        steps.append(f"install  brain {p['tag']} into {p['slot']}, beside brain {p['installed']} "
                     f"({p['base']} -m venv, then pip install \"{p['spec']}\")")
        steps.append(f"check    run by {p['tag']} before any switch: brain --version, brain doctor --quick, and the "
                     "guards letting git status pass")
        steps.append(f"switch   {Path(p['python']).parent.parent} -> {p['slot']} (a link renamed, even while a "
                     f"brain runs); then brain --version through it and the launcher, else back to {p['installed']}")
    elif p.get("spec"):
        steps.append(f"install  brain {p['tag']} into {Path(p['python']).parent.parent} "
                     f"(pip install \"{p['spec']}\"; in place: its pyvenv.cfg names no base interpreter for a slot)")
    if p.get("spec"):
        if p.get("launcher") and p.get("slot"):
            steps.append(f"launcher {p['launcher'][1]} left as it is: it runs {Path(p['python']).parent.parent}'s "
                         "Python, so it follows the switch")
        elif p.get("launcher"):
            steps.append(f"launcher {p['launcher'][0]} -> {p['launcher'][1]} (swapped in even while a brain runs)")
        if p.get("stamps"):
            steps.append(f"stamps   brain check --public --refresh by brain {p['tag']}: each local checkout of a "
                         "public repo re-checked and stamped for the push guard (one with uncommitted work skipped, "
                         "named)")
    steps += pin_lines(p)
    if p.get("spec"):
        steps.append(f"restart  brain tui and the sessions, to run {p['tag']}")
        steps.append(f"migrate  then brain migrate --plan, run by {p['tag']}: the steps its formats need (brain update "
                     "applies none)")
    if steps:
        out += ["", "The plan (brain update --yes, or the cockpit's u, runs it on the owner's yes):"
                if runs(p) else "To do by hand:", *(f"  {s}" for s in steps)]
    if p.get("blocked") and newer:
        out += ["", f"Not applicable here: {p['blocked']}"]
    if p.get("kept"):
        out += ["", f"Kept on this machine: {', '.join(p['kept'])} (brain update --to {p['kept'][0]} switches to it, "
                    "with no download)"]
    return out + migration_lines(p)


def pin_lines(p: dict) -> list[str]:
    """The plan's lines on the pin (none: it does not move)."""
    if not p.get("pin"):
        return []
    pin = p["pin"]
    name, where = Path(pin["file"]).name, Path(pin["file"]).parent
    if pin_writes(p):
        return [f"pin      {name} engine.pin {pin['from']} -> {pin['to']}: written and committed in {where} (this "
                "brain declares no installer of its own: no pin PR to review)",
                f"sync     brain sync in {where}, with {pin['to']} (the plugin's hooks and views)"]
    return [f"pin      {name} engine.pin {pin['from']} -> {pin['to']}: move it by a reviewed PR in {where} (shown, not "
            f"done here; until it merges, the installer's next -Apply installs {pin['from']} back)"]


def migration_lines(p: dict) -> list[str]:
    """The plan's line on the migrations pending on this machine (none: no line)."""
    if not p.get("migrations"):
        return []
    files = ", ".join(f"{Path(m['file']).name} v{m['from']} -> v{m['to']}" for m in p["migrations"])
    return ["", f"Migrations pending for brain {p['installed']}'s formats: {files} (brain migrate --plan, then "
                "--apply; brain update applies none)"]


# --- applying it: the owner's gesture only ---

def set_launcher(src: Path, dst: Path) -> str:
    """install.ps1's Set-Launcher in Python (wi-brain-install-running-exe): an identical launcher is left alone, a new
    one is copied beside it and swapped in with a short retry, and one still locked (Windows refuses to overwrite a
    running image, which a brain update run from it is) is renamed aside and removed on the next run. A launcher that
    cannot even be renamed is held open (an older engine started from it, before brain/__init__.py dropped the
    launcher from sys.path: wi-brain-release-apply-launcher-swap): its copy then waits beside it as ``<dst>.new``
    for the next run, which swaps it in or, finding it the same, removes it. Returns same, copied, swapped or
    pending."""
    import hashlib
    import shutil

    for old in dst.parent.glob(f"{dst.name}.old-*"):
        try:
            old.unlink()
        except OSError:
            pass
    new = dst.with_name(f"{dst.name}.new")
    if dst.is_file() and hashlib.sha256(dst.read_bytes()).digest() == hashlib.sha256(src.read_bytes()).digest():
        new.unlink(missing_ok=True)   # a swap left pending that another run completed
        return "same"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, new)
    for wait in (0.2, 0.4, 0.8, 1.6):
        try:
            os.replace(new, dst)
            return "copied"
        except OSError:
            time.sleep(wait)
    try:
        dst.rename(dst.with_name(f"{dst.name}.old-{datetime.now().strftime('%Y%m%d%H%M%S')}"))
    except OSError:
        return "pending"
    os.replace(new, dst)
    return "swapped"


def _git(root: Path, *args: str, runner=subprocess.run):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    cmd = ["git", "-C", str(root), *args]
    try:
        # UTF-8: git writes a path's own bytes, which Windows would read by its code page
        return runner(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                      stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.SubprocessError) as exc:   # git missing: said as a failure, never a traceback
        return subprocess.CompletedProcess(cmd, 127, "", str(exc))


def write_pin(file: Path, frm: str, to: str) -> None:
    """engine.pin ``frm`` -> ``to`` in config.json, its other keys, their order, its indent, its line endings and its
    BOM kept, written atomically (brain.stateio.write_atomic; git holds the previous version, so no .bak beside it).
    Raises ValueError when the file no longer pins ``frm`` (moved since the plan) or is not JSON."""
    def move(data: dict) -> None:
        eng = data.get("engine") if isinstance(data, dict) else None
        if not isinstance(eng, dict) or eng.get("pin") != frm:
            raise ValueError(f"{file.name} engine.pin is no longer {frm}: nothing written (brain update again)")
        eng["pin"] = to
    rewrite_json(file, move)


def rewrite_json(file: Path, change, write=None) -> None:
    """A JSON file (config.json) changed in place by ``change(data)``, its other keys, their order, the layout of what
    did not change (its indent, a one-line array on its line: brain.jsonkeep), its line endings and its BOM kept,
    written atomically (``write(file, text)``: brain.stateio.write_atomic by default; brain.stateio.write_state for a
    truth-local file, its integrity sidecar with it); ``change`` raises ValueError to write nothing, and so does a
    file that is not JSON."""
    from . import jsonkeep, stateio

    raw = file.read_bytes()
    text = raw.decode("utf-8-sig")
    data = json.loads(text)
    change(data)
    bom = "\ufeff" if raw.startswith(b"\xef\xbb\xbf") else ""
    (write or stateio.write_atomic)(file, bom + jsonkeep.rewrite(text, data))


def move_pin(p: dict, runner=subprocess.run) -> tuple[int, list[str]]:
    """The pin step of a brain without an installer of its own (COMPAT-5): config.json written and committed alone
    in the brain's repo (not pushed), then brain sync run with the venv's engine. Refused, nothing written, when the
    brain's root is not a git repo, config.json is not tracked there or it has changes not committed. In a repo with
    no commit yet, where nothing is committed, it is written and left to the first commit."""
    pin = p["pin"]
    file = Path(pin["file"])
    root = file.parent
    hand = f"move {file.name} engine.pin {pin['from']} -> {pin['to']} and commit it, then brain sync"
    branch, why = pin_branch(root, file.name, runner)
    if why:
        return 1, [f"pin      {why}: nothing written; {hand}"]
    try:
        write_pin(file, pin["from"], pin["to"])
    except (OSError, ValueError) as exc:
        return 1, [f"pin      {exc}"]
    if _unborn(root, runner):
        code, said = _sync(p["python"], root, runner)
        return code, [f"pin      {file.name} engine.pin {pin['from']} -> {pin['to']}, written in {root}, not committed: "
                      "this brain has no commit yet", *said,
                      f"to do    make its first commit: in {root}, git add -A, then git commit -m \"My brain\""]
    msg = f"brain update: engine.pin {pin['from']} -> {pin['to']}"
    done = _git(root, "commit", "--quiet", "-m", msg, "--", file.name, runner=runner)
    if done.returncode != 0:
        said = ((done.stdout or "") + (done.stderr or "")).strip().splitlines()[-10:]
        return 1, [f"pin      {file.name} engine.pin written ({pin['to']}), but git commit failed (exit "
                   f"{done.returncode}): commit it yourself, then brain sync", *said]
    out = [f"pin      {file.name} engine.pin {pin['from']} -> {pin['to']}, committed on {branch} in {root} "
           f"({msg!r}; not pushed)"]
    before = _uncommitted(root, runner)
    code, said = _sync(p["python"], root, runner)
    return code, [*out, *said, *_left_by_sync(root, before, runner)]


def _unborn(root: Path, runner) -> bool:
    """Whether the repo has a branch and no commit yet (git init, the first commit still to make)."""
    return (_git(root, "symbolic-ref", "--quiet", "HEAD", runner=runner).returncode == 0
            and _git(root, "rev-parse", "--verify", "--quiet", "HEAD", runner=runner).returncode == 1)


def _uncommitted(root: Path, runner) -> set[str] | None:
    """The files of the repo that git status names, by their path there; None when git cannot say."""
    said = _git(root, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all", runner=runner)
    return {row[3:] for row in (said.stdout or "").split("\0") if row} if said.returncode == 0 else None


def _left_by_sync(root: Path, before: set[str] | None, runner) -> list[str]:
    """The line on the files brain sync wrote and nothing committed: they are the owner's to look at and commit."""
    after = _uncommitted(root, runner)
    new = sorted((after or set()) - before) if before is not None else []
    if not new:
        return []
    names = ", ".join(new[:5]) + (f" and {len(new) - 5} more" if len(new) > 5 else "")
    return [f"to do    commit what brain sync wrote in {root}, {len(new)} file{'s' if len(new) > 1 else ''}: {names} "
            "(git status and git diff show them)"]


def pin_branch(root: Path, name: str, runner) -> tuple[str, str]:
    """(the brain's branch, '') when the pin may be written and committed there; else ('', why not)."""
    if _git(root, "rev-parse", "--show-toplevel", runner=runner).returncode != 0:
        return "", f"{root} is not a git repo (or git cannot run)"
    if _unborn(root, runner):
        return "HEAD", ""   # nothing is committed there, config.json no more than the rest
    branch = (_git(root, "rev-parse", "--abbrev-ref", "HEAD", runner=runner).stdout or "").strip()
    if not branch or branch == "HEAD":
        return "", f"{root} is on no branch (a detached HEAD)"
    if _git(root, "ls-files", "--error-unmatch", "--", name, runner=runner).returncode != 0:
        return "", f"{name} is not tracked in {root}"
    dirty = _git(root, "status", "--porcelain", "--", name, runner=runner)
    if dirty.returncode != 0 or (dirty.stdout or "").strip():
        return "", f"{name} has changes not committed (commit them, then brain update again)"
    return branch, ""


def _sync(python: str, root: Path, runner) -> tuple[int, list[str]]:
    """brain sync in the brain, run by the venv's engine (the one the pin now names)."""
    try:
        sync = runner([python, "-m", "brain", "--root", str(root), "sync"], capture_output=True, text=True,
                      stdin=subprocess.DEVNULL, cwd=str(root))
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, [f"sync     brain sync failed: {exc}; run it in {root}"]
    said = ((sync.stdout or "") + (sync.stderr or "")).strip().splitlines()
    if sync.returncode != 0:
        return 1, [f"sync     brain sync failed with exit code {sync.returncode}: run it in {root}", *said[-20:]]
    return 0, [f"synced   brain sync in {root}"]


def _refresh_stamps(p: dict, runner) -> list[str]:
    """The plan's stamps step: brain check --public --refresh run by the venv's engine, the one just installed (a
    stamp is valid only under the engine that made it), in the brain's root: its lines; [] when the plan has no such
    step; a failure is said, never an install failure (the push guard names the fix)."""
    if not p.get("stamps"):
        return []
    python, root = p["python"], Path(p["stamps"])
    hand = f"run brain check --public --history in each public checkout (brain check --public --refresh, in {root})"
    try:
        # -I: the engine just installed, never a checkout PYTHONPATH or the brain's root would put first; UTF-8: the
        # brain command writes UTF-8 to a pipe (a path with an accent, say)
        done = runner([python, "-I", "-m", "brain", "--root", str(root), "check", "--public", "--refresh"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                      cwd=str(root), timeout=STAMPS_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:
        return [f"stamps   not refreshed ({exc}): {hand}"]
    said = [ln for ln in ((done.stdout or "") + (done.stderr or "")).splitlines() if ln.strip()]
    if done.returncode == 2 and not any(ln.startswith(("stamps", "same", "stamped", "skip", "refused", "failed"))
                                        for ln in said):
        return [f"stamps   the installed brain has no check --public --refresh: {hand}"]
    return said or [f"stamps   brain check --public --refresh said nothing (exit {done.returncode})"]


def _in_place(p: dict, runner) -> tuple[bool, list[str]]:
    """The install over the active venv (a venv whose base interpreter is unknown): pip, the commits checked, the
    launcher swapped in. (failed, lines)."""
    import tempfile

    with tempfile.TemporaryDirectory(prefix="brain-lock-") as folder:
        for cmd in install_steps(p, p["python"], Path(folder)):
            try:
                proc = runner(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError) as exc:
                return True, [f"pip install failed: {exc}"]
            said = ((proc.stdout or "") + (proc.stderr or "")).strip()
            if proc.returncode != 0:
                return True, [f"{step_name(cmd, p['spec'])} failed with exit code {proc.returncode}",
                              *said.splitlines()[-20:]]
    out = [f"installed brain {p['tag']} into {Path(p['python']).parent.parent}", *_moved_since_verified(p)]
    if out[-1].startswith("refused"):
        return True, out
    said, failed = _swap_launcher(p.get("launcher"))
    return failed, out + said


def _swap_launcher(pair, src: Path | None = None) -> tuple[list[str], bool]:
    """The launcher on the PATH copied from ``src`` (default: the plan's): (lines, failed)."""
    if not pair:
        return [], False
    src, dst = src or Path(pair[0]), Path(pair[1])
    try:
        if not src.is_file():
            return [f"launcher {src} missing: rerun the installer"], False
        done = set_launcher(src, dst)
        if done == "pending":
            return [f"pending  {dst}.new: {dst} is held by a running brain; the one in place runs the same venv, and "
                    "the installer's next -Apply swaps it in (restart the sessions and the cockpit first)"], False
        return [f"{done} {dst}"], False
    except OSError as exc:
        return [f"launcher {dst}: {exc} (rerun installer/install.ps1 -Apply)"], True


def _blue_green(p: dict, runner) -> tuple[bool, list[str]]:
    """The new version in its own slot beside the active one (brain.slots): made and installed there, its commits
    checked, the health gate run by it; only then the switch of ``<BRAIN_HOME>/venv`` and the launcher, the watchdog
    after it, and back to the previous slot when the watchdog fails. Until the switch nothing the running brain uses
    has changed. (failed, lines)."""
    from . import slots

    dest, version, was = Path(p["slot"]), p["latest"], p["installed"]
    new_py = slots.python_of(dest)
    import tempfile

    with tempfile.TemporaryDirectory(prefix="brain-lock-") as folder:
        said = slots.create(dest, Path(p["base"]), p["spec"], runner,
                            install=lambda py: install_steps(p, str(py), Path(folder)))
    if said:
        return True, [*said, f"kept     brain {was}: nothing switched"]
    out = [f"installed brain {p['tag']} into {dest}, beside brain {was}", *_moved_since_verified({**p,
                                                                                                "python": str(new_py)})]
    if out[-1].startswith("refused"):
        return True, [*out, f"kept     brain {was}: nothing switched"]
    failed, said, before = switch_in(p, dest, version, runner)
    return failed, [*out, *said, *([] if failed else slots.prune([before]))]


def switch_in(p: dict, dest: Path, version: str, runner) -> tuple[bool, list[str], Path | None]:
    """The slot ``dest``, whose engine is ``version``, made the active one: its health gate, the switch, the watchdog,
    and back to the slot before when that fails (brain update's install, and brain.goback's way back). (failed, lines,
    the slot that was active)."""
    from . import slots

    was = p["installed"]
    bad = slots.smoke(slots.python_of(dest), version, Path(p["root"]) if p.get("root") else None, runner)
    if bad:
        return True, [*bad, f"kept     brain {was}: not switched; {dest} is left as it is, for a look"], None
    try:
        before = slots.switch(dest, aside_for=f"v{was}")
    except OSError as exc:
        return True, [f"switch   refused ({exc}): brain {was} still runs; close the cockpit and try again"], None
    out = [f"switched {slots.active_path()} -> {dest}" + (f" (was {before})" if before else "")]
    # the launcher on the PATH is left: the installer's runs <BRAIN_HOME>/venv's Python, so it follows the link (a
    # slot's own launcher would tie sys.executable, and the schedules it installs, to a slot a prune removes later)
    bad = slots.watch(version, Path(p["launcher"][1]) if p.get("launcher") else None, runner)
    if bad:
        return True, [*out, *bad, *_switch_back(p, before)], before
    return False, out, before


def _switch_back(p: dict, before: Path | None) -> list[str]:
    """The watchdog's way back: the link to the slot that was active (the launcher follows it)."""
    from . import slots

    if before is None:
        return ["back     no slot was active before: rerun the installer (install.ps1 -Apply)"]
    try:
        slots.switch(before)
    except OSError as exc:
        return [f"back     could not switch back to {before} ({exc}): rerun the installer (install.ps1 -Apply)"]
    return [f"back     {slots.active_path()} -> {before}: brain {p['installed']} runs again"]


def apply(p: dict, runner=subprocess.run) -> tuple[int, list[str]]:
    """Run a plan's install and launcher steps, then its pin step: moved, committed and synced for a brain without
    an installer of its own (:func:`move_pin`), shown only for one with (a reviewed PR): (exit code, what was done).
    A plan with no install but a pin to write moves the pin alone."""
    if not p.get("spec"):
        if pin_writes(p):
            return move_pin(p, runner)
        return 1, [p.get("blocked") or "nothing to apply"]
    if p.get("blocked"):
        return 1, [p["blocked"]]
    failed, out = (_blue_green if p.get("slot") else _in_place)(p, runner)
    if failed:
        return 1, out
    code, done = after_switch(p, runner)
    return code, out + done


def after_switch(p: dict, runner) -> tuple[int, list[str]]:
    """What follows the engine once it runs: the public stamps, the pin, the restart to do. (exit code, lines)."""
    code, out = 0, _refresh_stamps(p, runner)
    if pin_writes(p):
        code, moved = move_pin(p, runner)
        out += moved
    elif p.get("pin"):
        pin = p["pin"]
        out.append(f"to do    move {Path(pin['file']).name} engine.pin {pin['from']} -> {pin['to']} by a reviewed PR")
    out.append(f"restart  brain tui and the sessions, to run {p['tag']}")
    return code, out


def _moved_since_verified(p: dict) -> list[str]:
    """When the tag was verified: a commit pip recorded for brain or research-graph (both by the tag, from the
    engine's repo) other than the verified one means the tag moved between the check and the install: said (a
    warning, then a refusal line under engine.verify_tags), [] otherwise."""
    sig = p.get("signature") or {}
    if sig.get("status") != tagsig.VERIFIED:
        return []
    sites = _site_packages(Path(p["python"]))
    moved = [(d, got) for d in ("brain", "research_graph")
             for got in [tagsig.installed_commit(sites, d, p["repo"])] if got and got != sig["commit"]]
    if not moved:
        return []
    said = [f"warning  {d} was installed from commit {got[:12]}, not {sig['commit'][:12]} which the signed "
            f"{p['tag']} names: the tag moved during the install" for d, got in moved]
    said.append("repair   the venv holds code the signature does not cover: check the repo's tags (git ls-remote), "
                f"then {p['python']} -m pip install --force-reinstall \"{p['spec']}\"")
    if p.get("verify_tags"):
        said.append("refused  the launcher and the pin are left as they were")
    return said


def main(root: Path | None, *, check_only: bool, yes: bool, as_json: bool, refused: str = "",
         ask=None, out=print) -> int:
    """brain update: the plan (always), then on the owner's yes (--yes, or y in a terminal) its install."""
    from . import goback

    p = plan(check(root, refresh=True), root)
    p["kept"] = [tag for tag, _ in goback.kept()]
    if as_json:
        out(json.dumps(p, ensure_ascii=False, indent=1, sort_keys=True))
    else:
        out("\n".join(lines(p)))
    if check_only:
        return 0
    if not runs(p):
        return 1 if p.get("blocked", "").startswith("refused:") else 0   # a tag refused is a failure, not "nothing"
    if refused:
        out(f"brain update: {refused}; run it yourself in a terminal")
        return 1
    if not yes and not _owner_says_yes(p, ask, out):
        return 0
    code, done = apply(p)
    out("\n".join(done))
    return code


def _owner_says_yes(p: dict, ask, out) -> bool:
    """The owner's y at the prompt (a terminal), naming what runs: the install, the pin's move, or both."""
    moving = f"move engine.pin to {p['pin']['to']}, commit it and run brain sync" if pin_writes(p) else ""
    if p.get("spec"):
        question = f"Install brain {p['tag']}" + (f", {moving}" if moving else "")
        does = "installs it" + (" and moves the pin" if moving else "")
    else:
        question, does = moving[0].upper() + moving[1:], "moves the pin"
    if ask is None and not sys.stdin.isatty():
        out(f"brain update --yes {does}")
        return False
    if (ask or input)(f"{question} now? [y/N] ").strip().lower() in ("y", "yes", "o", "oui"):
        return True
    out("nothing installed" if p.get("spec") else "nothing moved")
    return False
