"""The release a wave will be (wi-brain-wave-version-forecast): ``brain wave check`` and ``brain next`` say whether the
next release is a patch or a minor one (from a tag 1.0.0 on, a patch, a minor or a major: docs/release.md « After
1.0 », wi-brain-release-preview-after-1-0), and why, from the release preview of the project's engine checkout
(``packages/brain/installer/release_check.py --preview --ref REF --json``), as soon as the first PR that tips it is
merged, so the version and the wave's name are decided before the version PR.

- **Which checkout**: the first repo of the project that holds :data:`SCRIPT` and is a clone of engine.repo, as the
  personal brain's config.json names it (never the project's own, which a project could commit); a project without the
  script has no forecast (nothing said), one whose repo holds it and is no such clone has one line that says so.
- **Which commit**: the remote's default branch as git last fetched it (``origin/HEAD``, else ``origin/main``, else
  HEAD), read with git: the checkout's working tree and branch are left as they are, and nothing is fetched (the
  forecast says the commit it read; ``git fetch`` makes it current). The preview that runs is that commit's own
  (its two scripts read with ``git show`` into a temporary folder), never the working tree's copy.
- **Which wave**: the wave whose release is the next patch or the next minor of the last tag, or from a tag 1.0.0 on
  its next major (the preview says ``major`` only then: before 1.0, 1.0.0 is the owner's to cut); a later wave gets
  no forecast.

A commit already previewed is read from the cache store (``<BRAIN_HOME>/cache/release-forecast.json``, one entry per
checkout, keyed by the commit's sha): ``brain next`` runs the preview once per fetch, not on every call.

Advisory: it never changes an exit code. It runs the script with this interpreter, bounded by :data:`TIMEOUT`; a
script that fails, hangs or prints garbage is said in one line (``forecast unknown: ...``).
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from . import paths

SCRIPT = "packages/brain/installer/release_check.py"
SCRIPTS = ("release_check.py", "changelog.py")   # the preview's files, beside each other (it imports changelog)
TIMEOUT = 60.0
REFS = ("origin/HEAD", "origin/main", "HEAD")
KINDS = ("patch", "minor", "major")   # in the order of the number they move, the least first


def _git(repo: Path, *args: str, timeout: float = 10.0) -> str:
    try:
        done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def checkout(repos: list[Path], engine: str) -> Path | None:
    """The first of ``repos`` that holds the release preview's script and is a clone of ``engine`` (owner/name,
    config.json engine.repo): the script is run, and another project's file of that path is not the engine's."""
    return next((Path(r) for r in repos if (Path(r) / SCRIPT).is_file() and _clones(Path(r), engine)), None)


def _clones(repo: Path, engine: str) -> bool:
    """Whether a remote of ``repo`` is the GitHub repo ``engine``, as git resolves it (``url.insteadOf``
    applied): the git config, which no commit changes."""
    from .public import repo_slug
    urls = (_git(repo, "remote", "get-url", name) for name in _git(repo, "remote").splitlines())
    return any(repo_slug(u).lower() == engine.lower() for u in urls) if engine else False


def default_ref(repo: Path) -> str:
    """The remote's default branch as last fetched (``origin/HEAD``'s target), else ``origin/main``, else HEAD."""
    target = _git(repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if target:
        return target
    return next((r for r in REFS[1:] if _git(repo, "rev-parse", "--verify", "--quiet", f"{r}^{{commit}}")), "HEAD")


def well_formed(data) -> bool:
    """Whether a preview's JSON holds what :func:`lines` reads (a later engine's copy may rename a key): a ``kind``
    of :data:`KINDS`, the versions ``patch`` and ``minor`` (and ``major``, which a preview from a tag 1.0.0 on gives
    and one before 1.0 or before wi-brain-release-preview-after-1-0 does not), each reason a schema (with its
    ``narrows``, a list, after 1.0) or an Upgrade step."""
    if not isinstance(data, dict) or data.get("kind") not in KINDS:
        return False
    named = KINDS if data.get("kind") == "major" or "major" in data else KINDS[:2]
    if not all(isinstance(data.get(k), str) and data.get(k) for k in named):
        return False
    reasons, tipped = data.get("reasons"), data.get("tipped_by")
    if not isinstance(reasons, list) or not all(_reason_formed(r) for r in reasons):
        return False
    return tipped is None or (isinstance(tipped, dict)
                              and all(isinstance(tipped.get(k), str) for k in ("sha", "subject")))


def _reason_formed(r) -> bool:
    """A reason :func:`lines` reads: a schema or an Upgrade step, with its path, and ``narrows`` a list when given."""
    return (isinstance(r, dict) and isinstance(r.get("path"), str) and r.get("kind") in ("schema", "upgrade")
            and (isinstance(r.get("narrows"), list) or "narrows" not in r))


def _cached(repo: Path, key: str) -> dict | None:
    try:
        got = json.loads(cache_file().read_text(encoding="utf-8")).get(str(repo))
    except (OSError, ValueError, AttributeError):
        return None
    return got["data"] if isinstance(got, dict) and got.get("key") == key and well_formed(got.get("data")) else None


def _keep(repo: Path, key: str, data: dict) -> None:
    """The forecast kept for that commit (the cache store's ``release-forecast.json``, one entry per checkout): the
    same commit gives the same forecast, so brain next runs the preview once per fetch."""
    f = cache_file()
    try:
        held = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
        held = held if isinstance(held, dict) else {}
        held[str(repo)] = {"key": key, "data": data}
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(held, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)
    except (OSError, ValueError):
        pass   # a cache: the next call runs the preview again


def cache_file() -> Path:
    """The cache's file, read at call time (BRAIN_HOME may move, in a test)."""
    return paths.brain_home() / "cache" / "release-forecast.json"


def _run(repo: Path, ref: str, timeout: float) -> dict:
    """The commit's own preview, run from a temporary folder: its data, or {"error": why}."""
    with tempfile.TemporaryDirectory(prefix="brain-forecast-") as tmp:
        for name in SCRIPTS:   # the commit's own scripts: the checkout's branch and working tree play no part
            text = _git(repo, "show", f"{ref}:{Path(SCRIPT).parent.as_posix()}/{name}")
            if not text:
                return {"error": f"{ref} has no {name}: not an engine checkout, or a ref git cannot read"}
            (Path(tmp) / name).write_text(text + "\n", encoding="utf-8")
        cmd = [sys.executable, "-I", str(Path(tmp) / Path(SCRIPT).name), "--repo", str(repo), "--preview",
               "--ref", ref, "--json"]
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            return {"error": f"the release preview took more than {timeout:g} s"}
        except OSError as exc:
            return {"error": f"the release preview cannot run: {exc}"}
    if done.returncode:
        why = (done.stderr.strip().splitlines() or [f"exit {done.returncode}"])[-1]
        if "unrecognized arguments" in why:   # a commit before this command: its preview reads only the working tree
            why = f"the release preview at {ref} predates the forecast (no --ref, --json): it comes with that engine"
        return {"error": why.removeprefix("release-preview: ")}
    try:
        data = json.loads(done.stdout)
    except ValueError:
        data = None
    if not well_formed(data):
        return {"error": "the release preview printed no forecast this engine reads (another engine's shape?)"}
    return data


def forecast(repos: list[Path], ref: str = "", *, engine: str, timeout: float = TIMEOUT) -> dict | None:
    """The preview of the project's engine checkout as data (release_check.py's ``--json`` keys, plus ``repo`` and
    ``ref``), or {"error": why, ...} when it cannot tell; None when no repo of the project holds
    the script. ``engine``: see :func:`checkout`. A commit
    already previewed is read from the cache (:func:`_keep`); an error is never kept."""
    repo = checkout(repos, engine)
    if repo is None:
        held = next((Path(r) for r in repos if (Path(r) / SCRIPT).is_file()), None)
        return held and {"error": f"{held.name} holds {SCRIPT}, not run: no remote of it is {engine or 'named'} "
                                  "(config.json engine.repo)", "repo": str(held), "ref": ref}
    ref = ref or default_ref(repo)
    where = {"repo": str(repo), "ref": ref}
    if ref.startswith("-"):
        return {"error": f"{ref!r} is no commit"} | where
    sha = _git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    data = _cached(repo, sha) if sha else None
    if data is None:
        data = _run(repo, ref, timeout)
        if sha and "error" not in data:
            _keep(repo, sha, data)
    return data | where


def concerns(fc: dict | None, release: str) -> bool:
    """Whether the forecast speaks of the wave planned as ``release``: the next patch, minor or (from a tag 1.0.0 on)
    major of its tag (an unknown forecast speaks of every wave: it says so once)."""
    if not fc:
        return False
    return "error" in fc or (bool(release) and release in (fc.get(k) for k in KINDS))


def lines(fc: dict | None, release: str) -> list[str]:
    """What brain wave check and brain next print about the wave planned as ``release``; [] when the forecast does not
    concern it."""
    if not concerns(fc, release):
        return []
    if "error" in fc:
        return [f"release forecast unknown: {fc['error']}"]
    kind = fc.get("kind") if fc.get("kind") in KINDS else "patch"
    planned = next(k for k in KINDS if fc.get(k) == release)   # concerns(): the wave is named for one of them
    out = [_head(fc, release, kind, planned)]
    if kind == "patch" or KINDS.index(kind) < KINDS.index(planned):   # nothing tipped it beyond what is planned
        return out
    tipped = fc.get("tipped_by")
    if tipped:
        pr = f" (PR #{tipped['pr']})" if tipped.get("pr") else ""
        out.append(f"  first tipped by {tipped.get('sha', '?')}{pr}: {tipped.get('subject', '')}")
    for r in fc.get("reasons") or []:
        out.append(f"  {_reason(r)}")
    return out


def _head(fc: dict, release: str, kind: str, planned: str) -> str:
    """The forecast's first line: the wave ``release``, planned as the ``planned`` of the tag, against the ``kind``
    the preview says."""
    at = f"release_check --preview of {fc.get('ref') or '?'} at {fc.get('sha') or '?'}"
    ships = fc.get(kind) or "?"
    if KINDS.index(kind) < KINDS.index(planned):
        return (f"release forecast: nothing pending makes a {planned} yet, the next release is the {kind} {ships}; "
                f"wave {release} is planned as the {planned} ({at})")
    if kind == "patch":
        return f"release forecast: wave {release} ships as the patch {ships}, as planned ({at})"
    renamed = (f", not the {planned} {release} it is named for: rename it before the version PR" if kind != planned
               else ", as planned")
    return f"release forecast: wave {release} ships as a {kind}, {ships}{renamed} ({at})"


def _reason(r: dict) -> str:
    """One reason's line: a schema that moved (before 1.0), only adds or narrows (after 1.0, its ``narrows``), or an
    Upgrade step beyond the standard ones (a major's after 1.0)."""
    if r.get("kind") != "schema":
        return f"an Upgrade step beyond the standard ones: {r.get('path', '?')}: {r.get('step', '')}"
    path, narrows = r.get("path", "?"), r.get("narrows")
    if not isinstance(narrows, list):
        return f"a registered schema moved: {path}"
    if narrows:
        return f"a registered schema narrows (a major's): {path}: {', '.join(str(n) for n in narrows)}"
    return f"a registered schema only adds (a minor's): {path}"
