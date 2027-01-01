"""The compiled content and the machine level's injection (wi-brain-compiled-content, step S5 of the one-brain design,
§4.7 and §8 bis), off the hot path: a detached job writes what the session start reads; the start reads files only.

**The job** (:func:`run`; ``brain rules compile``, and the SessionEnd hook ``compile.sh`` that starts it detached
when ``config.json`` ``compiled.on`` is true):

1. ``git fetch origin main`` in the brain's repo (unless the ref is frozen, or ``--no-fetch``); a fetch that fails is
   no failure: the job goes on with the ref it has, and says so (offline);
2. the snapshot: ``BRAIN_HOME/content/current/`` holds the files the injection reads (config.json, its ``rules``,
   its ``rules_diff.subjects``) as they are at the ref's commit (``git cat-file``, never the working copy), with a
   ``sha`` file and ``meta.json``; it is written beside it and swapped in, so a reader sees the old one or the new one;
3. the levels, each with its cap (:data:`LEVELS`): ``global`` (the snapshot's rules), ``machine`` (this machine's own
   file ``BRAIN_HOME/machine/rules.md`` and its facts, dated) and ``project`` (the project-on-machine file
   ``BRAIN_HOME/machine/projects/<project>.md``); only those texts are approved as instructions (the snapshot of main,
   or this machine's own files); what the job adds itself (the offline line, the held-out line, the facts) follows a
   fixed template with its names filtered (:func:`safe`);
4. the budget: each level's cap, then a total per session; over them, a preference is held out into an index read on
   demand (``index.md``), from the global level's end first; a locked line (``<!-- lock -->``) or a guardrail (a unit
   that touches a guardrail subject of the owner's subject list, brain.rulesdiff) is never cut, even over the budget
   (``over`` then says so, and ``brain rules explain --check`` fails); with no subject list, nothing is a preference;
5. ``BRAIN_HOME/compiled/<project>/`` (``_default`` for a folder of no project, a project only when it has its own
   file): ``global.txt``, ``machine.txt``, ``project.txt``, ``subagent.txt`` (the locks, the guardrails and the
   machine's facts alone: ``compiled.subagents`` ``all`` gives a subagent the session's global text), ``index.md``
   and ``meta.json``; ``compiled/paths.tsv`` maps a project's folder to its directory for the hooks, ``compiled/stamp``
   holds the job's time in epoch seconds (a hook reads it in bash builtins to say the content is stale);
6. the heartbeat, in counts only (§8 bis): ``BRAIN_HOME/heartbeat.json`` (engine, engine.min, the rules' sha and
   fetch, the last memory sync's counts); ``brain status --machines`` reads it and the ones the other machines publish
   on their ``machines/<name>`` branch (``machines/<name>/heartbeat.json``; the publication is brain adopt's, S6).

**The hooks** (bash builtins, no process but one awk): ``inject-rules.sh`` reads ``compiled/<project>/global.txt``
(a subagent: ``subagent.txt``) when ``compiled/stamp`` exists and config.json's ``compiled.on`` is true, else the
rules as before; ``inject-level.sh machine|project`` prints its level's file, and ``compile.sh`` starts the job at
SessionEnd, both registered only when ``compiled.on`` is true (brain.render.OPTIONAL_HOOKS). Turned off, the start
reads the rules as before at once; ``brain rules compile --clear`` removes what is left.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import config, paths

V = 1
LEVELS = ("global", "machine", "project")   # the global notes' level comes with the memory layout (S5b)
CAPS = {"global": 9000, "machine": 2000, "project": 2000}   # characters; Claude Code cuts a hook's text at 10,000
TOTAL = 12000          # characters per session, every level together
HOOK_CUT = 10000       # a cap above it would be cut by Claude Code in silence: refused
STALE_DAYS = 7         # the hooks say the compiled content is older than this
SILENT_DAYS = 7        # brain status --machines: one alert for a machine silent this long
REF = "origin/main"
FETCH_TIMEOUT = 60
DEFAULT = "_default"   # the folder of no project
LOCK = re.compile(r"[ \t]*<!--[ \t]*lock(:[ \t]*[A-Za-z0-9_.-]+)?[ \t]*-->")   # brain.floor.LOCK's marker
HEADING = re.compile(r"#{1,6} ")
ITEM = re.compile(r"(?:[-*+]|\d+[.)])[ \t]")
FROZEN = re.compile(r"^(?:[0-9a-f]{40}|v\d+\.\d+\.\d+)$")
NAME = re.compile(r"[^a-z0-9._-]")
FACT_KEYS = ("os", "arch", "type", "cluster", "gpu", "ecc", "battery", "encrypted", "cpu_cores", "ram_gb")


class CompileError(Exception):
    """The job could not write a snapshot (no ref, no repo): the last one is kept."""


def safe(name: object) -> str:
    """A name as a template writes it: ``[a-z0-9._-]``, 60 characters at most (spec one-brain §4.7)."""
    return NAME.sub("", str(name).lower())[:60]


def when(value: object) -> str:
    """A date or time as a template writes it: ``[0-9TZ:.-]``, 25 characters at most."""
    return re.sub(r"[^0-9TZ:.-]", "", str(value))[:25]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- the settings ---

@dataclass
class Settings:
    on: bool = False
    ref: str = REF
    caps: dict = field(default_factory=lambda: dict(CAPS))
    total: int = TOTAL
    subagents: str = "guards"   # guards (the spec's) or all

    @property
    def frozen(self) -> bool:
        return bool(FROZEN.match(self.ref))


def settings(cfg: config.Config) -> Settings:
    """``config.json`` ``compiled``: on, ref, caps, total, subagents; the defaults for what it does not say."""
    raw = cfg.data.get("compiled") if cfg.data else None
    raw = raw if isinstance(raw, dict) else {}
    caps = dict(CAPS)
    for k, v in (raw.get("caps") or {}).items():
        if k in caps and type(v) is int and 0 < v <= HOOK_CUT:   # a bool is no cap
            caps[k] = v
    total = raw.get("total")
    sub = raw.get("subagents")
    return Settings(on=raw.get("on") is True, ref=str(raw.get("ref") or REF), caps=caps,
                    total=total if isinstance(total, int) and total > 0 else TOTAL,
                    subagents=sub if sub in ("guards", "all") else "guards")


def home() -> Path:
    return paths.brain_home()


def content_dir(h: Path | None = None) -> Path:
    return (h or home()) / "content"


def compiled_dir(h: Path | None = None) -> Path:
    return (h or home()) / "compiled"


def machine_dir(h: Path | None = None) -> Path:
    return (h or home()) / "machine"


# --- the snapshot ---

def _git(top: Path, *args: str, timeout: float = 30, binary: bool = False):
    r = subprocess.run(["git", "-C", str(top), *args], capture_output=True, timeout=timeout)
    if r.returncode:
        raise CompileError(f"git {' '.join(args[:2])}: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout if binary else r.stdout.decode("utf-8", "replace").strip()


def _fetch(top: Path, ref: str) -> tuple[str, str]:
    """('ok' | 'failed', why): fetch the ref's branch from its remote."""
    remote, _, branch = ref.partition("/")
    try:
        _git(top, "fetch", "--quiet", remote, branch, timeout=FETCH_TIMEOUT)
        return "ok", ""
    except (CompileError, subprocess.TimeoutExpired, OSError) as exc:
        return "failed", str(exc)[:200]


def _resolve(top: Path, ref: str) -> tuple[str, str]:
    """(the ref used, its commit): the ref, else ``main`` for the default ref of a repo with no remote."""
    for r in (ref, "main") if ref == REF else (ref,):
        try:
            return r, _git(top, "rev-parse", "--verify", "--quiet", f"{r}^{{commit}}")
        except CompileError:
            continue
    raise CompileError(f"no commit for {ref}")


def _approved_paths(top: Path, sha: str, prefix: str) -> list[str]:
    """config.json at the commit, its rules and its subject list, as paths of the repo (never the working copy's)."""
    cfg_path = f"{prefix}config.json"
    try:
        data = json.loads(_git(top, "show", f"{sha}:{cfg_path}"))
    except (CompileError, ValueError):
        return []
    wanted = [r for r in data.get("rules") or [] if isinstance(r, str) and r]
    subjects = (data.get("rules_diff") or {}).get("subjects") if isinstance(data.get("rules_diff"), dict) else None
    if isinstance(subjects, str) and subjects:
        wanted.append(subjects)
    out = [cfg_path]
    for w in wanted:
        p = os.path.normpath(prefix + w).replace("\\", "/")
        if not p.startswith("../") and p not in out:
            out.append(p)
    return out


def _blobs(top: Path, sha: str, files: list[str]) -> dict[str, bytes]:
    """{path: its bytes at the commit}, one ``git cat-file --batch`` for all of them (``git archive`` walks the
    whole tree: over 30 s on a large brain); a path missing at the commit is left out."""
    specs = "".join(f"{sha}:{f}\n" for f in files).encode("utf-8")
    r = subprocess.run(["git", "-C", str(top), "cat-file", "--batch"], input=specs, capture_output=True, timeout=30)
    if r.returncode:
        raise CompileError(f"git cat-file: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    out, buf = {}, io.BytesIO(r.stdout)
    for f in files:
        head = buf.readline().decode("utf-8", "replace").split()
        if len(head) != 3 or head[1] != "blob":
            continue   # "<spec> missing", or a tree
        out[f] = buf.read(int(head[2]))
        buf.read(1)   # the newline after the contents
    return out


def _extract(blobs: dict[str, bytes], into: Path) -> None:
    root = into.resolve()
    for name, data in blobs.items():
        dest = (into / name).resolve()
        if root not in dest.parents:
            raise CompileError(f"{name}: outside the snapshot")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)


def _swap(new: Path, current: Path, old: Path) -> None:
    """``new`` becomes ``current``: the old one moved aside to ``old`` first, removed after."""
    shutil.rmtree(old, ignore_errors=True)
    if current.exists():
        current.rename(old)
    try:
        new.rename(current)
    except OSError:   # a reader holding a file open on Windows: the old one back, never no folder at all
        if old.exists() and not current.exists():
            old.rename(current)
        raise
    shutil.rmtree(old, ignore_errors=True)


@dataclass
class Snapshot:
    ref: str
    sha: str
    fetch: str            # ok, failed, frozen, skipped
    fetch_error: str = ""
    prefix: str = ""      # config.json's folder in the repo, '' at its root
    files: list = field(default_factory=list)
    root: Path | None = None   # content/current

    def file(self, repo_path: str) -> Path:
        return self.root / repo_path


def snapshot(cfg: config.Config, st: Settings, *, fetch: bool = True, h: Path | None = None) -> Snapshot:
    """Write ``content/current`` from the ref's commit (see the module's docstring)."""
    if cfg.file is None:
        raise CompileError("no config.json")
    top = Path(_git(cfg.root, "rev-parse", "--show-toplevel"))
    prefix = os.path.relpath(cfg.file.parent.resolve(), top.resolve()).replace("\\", "/")
    prefix = "" if prefix == "." else prefix + "/"
    if st.frozen:
        state, why = "frozen", ""
    elif fetch and "/" in st.ref:
        state, why = _fetch(top, st.ref)
    else:
        state, why = "skipped", ""
    ref, sha = _resolve(top, st.ref)
    files = _approved_paths(top, sha, prefix)
    if not files:
        raise CompileError(f"no config.json at {ref}@{sha[:7]}")
    base = content_dir(h)
    base.mkdir(parents=True, exist_ok=True)
    new = base / "next"
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir()
    blobs = _blobs(top, sha, files)
    files = list(blobs)
    _extract(blobs, new)
    (new / "sha").write_text(sha + "\n", encoding="utf-8")
    meta = {"v": V, "ref": ref, "sha": sha, "at": _now(), "fetch": state, "files": files}
    (new / "meta.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    _swap(new, base / "current", base / "previous")
    return Snapshot(ref, sha, state, why, prefix, files, base / "current")


# --- the units and the budget ---

@dataclass
class Seg:
    """A unit of a level's text: a heading, a blank line, or a rule (a list item with its continuation, a
    paragraph) classed lock, guardrail or preference."""
    text: str
    cls: str
    line: int
    heading: str = ""
    level: str = ""


def _classer(subjects):
    if subjects is None:
        return lambda text, heading: "guardrail"
    from . import rulesdiff

    guard = {s.id for s in subjects.subjects if s.kind == "guardrail"}

    def cls(text: str, heading: str) -> str:
        claims, touched = rulesdiff.classify(text, subjects, heading)
        hit = {c["subject"] for c in claims} | set(touched)
        return "guardrail" if hit & guard else "preference"
    return cls


def segments(text: str, subjects=None, level: str = "") -> list[Seg]:
    """The text cut into units (see :class:`Seg`); joined back they give the text."""
    cls = _classer(subjects)
    out: list[Seg] = []
    cur: list[str] = []
    heading, start = "", 0

    def flush():
        if cur:
            body = "".join(cur)
            out.append(Seg(body, "lock" if LOCK.search(body) else cls(body, heading), start, heading, level))
            cur.clear()

    for n, line in enumerate(text.splitlines(keepends=True), 1):
        bare = line.rstrip("\n")
        if HEADING.match(bare):
            flush()
            heading = bare.lstrip("#").strip()
            out.append(Seg(line, "heading", n, heading, level))
        elif not bare.strip():
            flush()
            out.append(Seg(line, "blank", n, heading, level))
        elif not cur or ITEM.match(bare):
            flush()
            cur.append(line)
            start = n
        else:
            cur.append(line)
    flush()
    return out


def join(segs: list[Seg]) -> str:
    """The kept units as text: a heading left with no rule under it dropped, blank lines never doubled."""
    rules_after: dict[int, bool] = {}
    for i, s in enumerate(segs):   # a rule before the next heading of its depth or above: its section's own or a
        if s.cls != "heading":     # subsection's
            continue
        depth = len(s.text) - len(s.text.lstrip("#"))
        rules_after[i] = False
        for t in segs[i + 1:]:
            if t.cls == "heading" and len(t.text) - len(t.text.lstrip("#")) <= depth:
                break
            if t.cls not in ("heading", "blank"):
                rules_after[i] = True
                break
    out, blank = [], True
    for i, s in enumerate(segs):
        if s.cls == "heading" and not rules_after.get(i):
            continue
        if s.cls == "blank":
            if blank:
                continue
            blank = True
        else:
            blank = False
        out.append(s.text if s.text.endswith("\n") else s.text + "\n")
    return "".join(out).rstrip("\n") + "\n" if out else ""


def held_line(n: int, index: Path) -> str:
    return (f"{n} preference rule(s) held out of this session's budget (brain rules explain): read "
            f"{index.as_posix()} when a task touches them.\n")


def fit(levels: dict[str, list[Seg]], extra: dict[str, str], caps: dict, total: int,
        index: Path) -> tuple[dict[str, str], list[Seg], bool]:
    """Each level's text within its cap, then all of them within the total: a preference is held out from the end
    of the global level first, then the machine's, then the project's; a lock or a guardrail never. ``extra``: the
    fixed-template text a level starts (the offline line) or ends with (the facts), never cut. Returns ({level:
    text}, the held units, over: a level or the total still over its budget)."""
    kept = {k: list(v) for k, v in levels.items()}
    held: list[Seg] = []

    def text(k: str) -> str:
        body = join(kept[k])
        if k == "global" and held:
            body += held_line(len(held), index)
        return extra.get(k + ":head", "") + body + extra.get(k, "")

    def cut(k: str) -> bool:
        for i in range(len(kept[k]) - 1, -1, -1):
            if kept[k][i].cls == "preference":
                held.insert(0, kept[k].pop(i))
                return True
        return False

    for k in LEVELS:
        while len(text(k)) > caps[k] and cut(k):
            pass
    while sum(len(text(k)) for k in LEVELS) > total and any(cut(k) for k in LEVELS):
        pass
    out = {k: text(k) if join(kept[k]) or extra.get(k) else "" for k in LEVELS}
    over = any(len(out[k]) > caps[k] for k in LEVELS) or sum(len(v) for v in out.values()) > total
    return out, held, over


# --- the machine level ---

def facts_line(h: Path | None = None) -> str:
    """This machine's facts, dated, in a fixed template (``brain doctor`` writes ``facts.json``); '' with none."""
    try:
        data = json.loads((h or home()).joinpath("facts.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    facts = data.get("facts") if isinstance(data.get("facts"), dict) else {}
    parts = []
    for k in FACT_KEYS:
        f = facts.get(k)
        v = f.get("value") if isinstance(f, dict) else None
        if isinstance(v, bool):
            parts.append(f"{k} {'yes' if v else 'no'}")
        elif isinstance(v, (int, float)) or (isinstance(v, str) and safe(v)):
            parts.append(f"{k} {safe(v) if isinstance(v, str) else v}")
    if not parts:
        return ""
    return f"This machine, {safe(data.get('machine', ''))} (facts of {when(data.get('at', ''))[:10]}): " \
           + ", ".join(parts) + ".\n"


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8").replace("\r", "").replace("\t", " ")
    except (OSError, UnicodeDecodeError):
        return ""


def _offline_line(snap: Snapshot, last_ok: str) -> str:
    if snap.fetch != "failed":
        return ""
    return (f"Offline: these are the rules of {safe(snap.ref.split('/')[-1])}@{snap.sha[:7]} as last fetched"
            f"{' on ' + when(last_ok)[:10] if last_ok else ''}; the fetch failed (brain rules explain).\n")


# --- the job ---

def _norm(p: str | Path) -> str:
    s = str(p).replace("\\", "/").rstrip("/").lower()
    m = re.match(r"^/([a-z])(/|$)", s)
    return f"{m.group(1)}:{s[2:]}" if m else s


def _project_files(h: Path) -> dict[str, Path]:
    d = machine_dir(h) / "projects"
    return {safe(p.stem): p for p in sorted(d.glob("*.md"))} if d.is_dir() else {}


def _subjects(snap: Snapshot):
    from . import rulesdiff

    try:
        data = json.loads(snap.file(snap.prefix + "config.json").read_text(encoding="utf-8"))
        rel = (data.get("rules_diff") or {}).get("subjects")
        f = snap.file(os.path.normpath(snap.prefix + rel).replace("\\", "/")) if rel else None
        return rulesdiff.load_subjects(f) if f and f.is_file() else None
    except (OSError, ValueError, AttributeError, rulesdiff.RulesDiffError):
        return None


def _global_text(snap: Snapshot) -> str:
    try:
        data = json.loads(snap.file(snap.prefix + "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    texts = []
    for r in data.get("rules") or []:
        f = snap.file(os.path.normpath(snap.prefix + str(r)).replace("\\", "/"))
        if f.is_file():
            texts.append(_read(f))
    return "\n".join(t if t.endswith("\n") or not t else t + "\n" for t in texts)


def _last_ok(h: Path) -> str:
    try:
        old = json.loads((compiled_dir(h) / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(old.get("fetched_at") or "")


def _index(held: list[Seg]) -> str:
    """The held-out rules, read on demand; '' when none was held out."""
    if not held:
        return ""
    return ("# Rules held out of the injection\n\nOver this session's budget (brain rules explain); read them when a "
            "task touches them.\n" + "".join(f"\n## {s.level}: {s.heading or '(top)'} (line {s.line})\n\n{s.text}"
                                             for s in held))


def _write_texts(out: Path, files: dict[str, str]) -> None:
    """Each file written; ``index.md`` empty is removed (a run that held nothing out leaves none)."""
    for name, text in files.items():
        if name == "index.md" and not text:
            (out / name).unlink(missing_ok=True)
        else:
            (out / name).write_text(text, encoding="utf-8", newline="\n")


def _units(segs: list[Seg]) -> dict[str, int]:
    return {c: sum(1 for s in segs if s.cls == c) for c in ("lock", "guardrail", "preference")}


def compile_project(name: str, st: Settings, glob: list[Seg], head: str, machine: list[Seg], facts: str,
                    project_text: str, subjects, out: Path, snap: Snapshot) -> dict:
    """One project's directory (see the module's docstring); its meta.json returned."""
    out.mkdir(parents=True, exist_ok=True)
    index = out / "index.md"
    levels = {"global": glob, "machine": machine, "project": segments(project_text, subjects, "project")}
    texts, held, over = fit(levels, {"global:head": head, "machine": facts}, st.caps, st.total, index)
    guards = [s for s in glob if s.cls in ("lock", "guardrail", "heading", "blank")]
    sub = (head + join(guards) if st.subagents == "guards" else texts["global"]) + facts
    over = over or len(sub) > st.caps["global"]   # a subagent's hook is cut at 10,000 too: its guards are never cut
    _write_texts(out, {"global.txt": texts["global"], "machine.txt": texts["machine"],
                       "project.txt": texts["project"], "subagent.txt": sub, "index.md": _index(held)})
    meta = {"v": V, "project": name, "at": _now(), "ref": snap.ref, "sha": snap.sha, "fetch": snap.fetch,
            "subjects": subjects is not None, "subagents": st.subagents, "total": st.total, "over": over,
            "levels": {k: {"chars": len(texts[k]), "cap": st.caps[k], "units": _units(levels[k]),
                           "held": sum(1 for s in held if s.level == k)} for k in LEVELS},
            "subagent_chars": len(sub),
            "held": [{"level": s.level, "heading": s.heading, "line": s.line,
                      "first": s.text.strip().splitlines()[0][:80]} for s in held]}
    (out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return meta


def run(cfg: config.Config | None = None, *, fetch: bool = True, h: Path | None = None) -> dict:
    """The job: the snapshot, every project's directory, the paths map, the stamp and the heartbeat. Returns the
    state written to ``compiled/state.json``."""
    cfg = cfg or config.load()
    h = h or home()
    st = settings(cfg)
    snap = snapshot(cfg, st, fetch=fetch, h=h)
    subjects = _subjects(snap)
    last_ok = _now() if snap.fetch == "ok" else _last_ok(h)
    head = _offline_line(snap, last_ok)
    glob = segments(_global_text(snap), subjects, "global")
    # a floor-only machine (config.json floor.only) gets the locked rules alone: inject-rules.sh keeps them from the
    # global level; the machine and project levels stay empty
    floor_only = isinstance(cfg.data.get("floor"), dict) and cfg.data["floor"].get("only") is True
    machine = [] if floor_only else segments(_read(machine_dir(h) / "rules.md"), subjects, "machine")
    facts = "" if floor_only else facts_line(h)
    base = compiled_dir(h)
    new = content_dir(h) / "compiled.next"   # the work folders under content/: one store each (brain.classes)
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    metas = {DEFAULT: compile_project(DEFAULT, st, glob, head, machine, facts, "", subjects, new / DEFAULT, snap)}
    roots = _project_roots(cfg)
    lines = []
    for name, f in _project_files(h).items():
        text = "" if floor_only else _read(f)
        metas[name] = compile_project(name, st, glob, head, machine, facts, text, subjects, new / name, snap)
        if name in roots:
            lines.append((_norm(roots[name]), name))
    lines.sort(key=lambda pn: len(pn[0]), reverse=True)   # the longest folder first: the hooks take the first
    (new / "paths.tsv").write_text("".join(f"{p}\t{n}\n" for p, n in lines), encoding="utf-8", newline="\n")
    state = {"v": V, "at": _now(), "ref": snap.ref, "sha": snap.sha, "fetch": snap.fetch,
             "fetch_error": snap.fetch_error, "fetched_at": last_ok, "projects": sorted(metas),
             "over": sorted(k for k, m in metas.items() if m["over"])}
    (new / "state.json").write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")
    (new / "stamp").write_text(f"{int(time.time())}\n", encoding="utf-8", newline="\n")
    _swap(new, base, content_dir(h) / "compiled.previous")
    write_heartbeat(cfg, state, h)
    return state


def _project_roots(cfg: config.Config) -> dict[str, Path]:
    from . import projects

    try:
        return {safe(n): p.root for n, p in projects.load(cfg.root).items()}
    except Exception:   # noqa: BLE001 - a registry that does not load maps no folder: the default applies
        return {}


def clear(h: Path | None = None) -> bool:
    """``compiled.on`` turned off: the compiled content removed, so the hooks read the rules as before."""
    base = compiled_dir(h)
    if not base.exists():
        return False
    shutil.rmtree(base, ignore_errors=True)
    return True


# --- the heartbeat (§8 bis), counts only ---

def heartbeat(cfg: config.Config, state: dict, h: Path | None = None) -> dict:
    from . import __version__, machine, skew

    h = h or home()
    try:
        last = json.loads((h / "memory-sync" / "last.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = {}

    def n(key):
        v = last.get(key)
        return len(v) if isinstance(v, list) else 0

    try:
        below = skew.below_min(cfg.root)
    except Exception:   # noqa: BLE001 - a count that cannot be read stays unknown
        below = None
    return {"v": V, "machine": safe(machine.name()), "at": _now(), "engine": safe(__version__),
            "engine_min_ok": None if below is None else not below,
            "rules": {"sha": safe(state.get("sha", ""))[:12], "fetch": safe(state.get("fetch", "")),
                      "at": when(state.get("at", ""))},
            "memory": {"at": when(last.get("at", "")), "result": safe(last.get("result", "")),
                       "imported": n("imported"), "exported": n("exported"), "conflicts": n("conflicts"),
                       "held": n("hits"), "left": n("left")}}


def write_heartbeat(cfg: config.Config, state: dict, h: Path | None = None) -> dict:
    hb = heartbeat(cfg, state, h)
    f = (h or home()) / "heartbeat.json"
    f.write_text(json.dumps(hb, indent=1) + "\n", encoding="utf-8")
    return hb


def machines(cfg: config.Config, h: Path | None = None, now: float | None = None) -> list[dict]:
    """Each machine's heartbeat: this machine's file, then the ``machines/<name>/heartbeat.json`` of each
    ``origin/machines/*`` branch of the brain's repo; each with its age in days and ``silent`` past
    :data:`SILENT_DAYS`."""
    now = now or time.time()
    out: dict[str, dict] = {}
    try:
        mine = json.loads(((h or home()) / "heartbeat.json").read_text(encoding="utf-8"))
        out[safe(mine.get("machine", "")) or "?"] = {**mine, "source": "local"}
    except (OSError, ValueError):
        pass
    try:
        top = Path(_git(cfg.root, "rev-parse", "--show-toplevel"))
        refs = _git(top, "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin/machines/").splitlines()
    except (CompileError, OSError, subprocess.TimeoutExpired):
        refs = []
    for ref in refs:
        rest = ref.split("machines/", 1)[-1]
        name = safe(rest)
        if not name or name != rest or name in out:   # machines/a/b, or a name the filter changes: not a machine
            continue
        try:
            hb = json.loads(_git(top, "show", f"{ref}:machines/{name}/heartbeat.json"))
        except (CompileError, ValueError):
            continue
        if isinstance(hb, dict) and hb.get("v") == V:
            out[name] = {**hb, "source": ref}
    rows = []
    for name, hb in sorted(out.items()):
        try:
            at = datetime.strptime(str(hb.get("at")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
            age = round((now - at) / 86400, 1)
        except ValueError:
            age = None
        rows.append({**hb, "machine": name, "age_days": age, "silent": age is None or age > SILENT_DAYS})
    return rows


def render_machines(rows: list[dict]) -> list[str]:
    if not rows:
        return ["no heartbeat: none written here yet (brain rules compile) and no machines/<name> branch fetched"]
    never = [r["machine"] for r in rows if not r.get("at")]
    silent = [r["machine"] for r in rows if r["silent"] and r.get("at")]
    out = [f"ALERT: silent for more than {SILENT_DAYS} days: {', '.join(silent)}"] if silent else []
    if never:
        out.append(f"no news yet (an engine that does not publish its version, or never seen): {', '.join(never)}")
    out.append(f"{'machine':<16} {'engine':<10} {'wanted':<10} {'last news':<20} {'age':>6}  {'min':<4} {'rules':<9} "
               f"{'fetch':<8} memory")
    for r in rows:
        mem = r.get("memory") or {}
        mn = {True: "ok", False: "LOW", None: "?"}.get(r.get("engine_min_ok"), "?")
        age = "?" if r.get("age_days") is None else f"{r['age_days']}d"
        out.append(f"{r['machine']:<16} {str(r.get('engine') or '?'):<10} {str(r.get('desired') or '?'):<10} "
                   f"{str(r.get('at') or '-'):<20} {age:>6}  {mn:<4} "
                   f"{str((r.get('rules') or {}).get('sha', ''))[:7]:<9} {str((r.get('rules') or {}).get('fetch', '')):<8} "
                   f"{mem.get('result') or '-'} +{mem.get('imported', 0)}/-{mem.get('exported', 0)} "
                   f"conflicts {mem.get('conflicts', 0)} held {mem.get('held', 0)}")
    return out


# --- brain rules explain ---

def project_for(cfg: config.Config, cwd: Path, h: Path | None = None) -> str:
    """The compiled directory the hooks pick for a folder: the longest ``paths.tsv`` prefix, else ``_default``."""
    here = _norm(cwd)
    try:
        lines = (compiled_dir(h) / "paths.tsv").read_text(encoding="utf-8").splitlines()
    except OSError:
        return DEFAULT
    for line in lines:
        prefix, _, name = line.partition("\t")
        if prefix and (here == prefix or here.startswith(prefix + "/")):
            return name
    return DEFAULT


def explain(cfg: config.Config, project: str | None = None, cwd: Path | None = None,
            h: Path | None = None) -> dict:
    """What the session start injects here, and why: {on, state, project, meta}; meta None when nothing is
    compiled (the hooks then read the rules from config.json as before)."""
    st = settings(cfg)
    name = safe(project) if project else project_for(cfg, cwd or Path.cwd(), h)
    base = compiled_dir(h)
    try:
        state = json.loads((base / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = None
    d = base / name if (base / name).is_dir() else base / DEFAULT
    try:
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = None
    return {"on": st.on, "settings": {"ref": st.ref, "caps": st.caps, "total": st.total,
                                      "subagents": st.subagents},
            "project": d.name if meta else name, "dir": str(d), "state": state, "meta": meta}


def render_explain(x: dict) -> list[str]:
    out = [f"compiled content: {'on' if x['on'] else 'off'} (config.json compiled.on)"]
    meta, state = x["meta"], x["state"]
    if meta is None:
        out.append("nothing compiled here: the session start reads config.json's rules from the working copy, as "
                   "before" + (" (brain rules compile writes it)" if x["on"] else ""))
        return out
    out.append(f"project: {x['project']} ({x['dir']})")
    out.append(f"rules: {meta['ref']}@{meta['sha'][:7]}, fetch {meta['fetch']}, compiled {meta['at']}")
    if state and state.get("fetch") == "failed":
        out.append(f"  the last fetch failed: {state.get('fetch_error') or '?'}; last fetched "
                   f"{state.get('fetched_at') or 'never'}")
    if not meta.get("subjects"):
        out.append("  no subject list (config.json rules_diff.subjects): every rule is held a guardrail, none cut")
    total = 0
    for k in LEVELS:
        lv = meta["levels"][k]
        total += lv["chars"]
        u = lv["units"]
        out.append(f"  {k:<8} {lv['chars']:>6} / {lv['cap']:<6} chars  lock {u['lock']}, guardrail {u['guardrail']}, "
                   f"preference {u['preference']}, held {lv['held']}")
    out.append(f"  total    {total:>6} / {meta['total']:<6} chars{'  OVER: a lock or a guardrail is never cut' if meta['over'] else ''}")
    out.append(f"  subagent {meta['subagent_chars']:>6} chars ({meta['subagents']}: "
               f"{'locks, guardrails and facts' if meta['subagents'] == 'guards' else 'the global text and facts'})")
    if meta["held"]:
        out.append(f"held out ({len(meta['held'])}), in {Path(x['dir']) / 'index.md'}:")
        out += [f"  {h['level']}:{h['line']} {h['heading'] or '(top)'}: {h['first']}" for h in meta["held"]]
    return out


# --- the SessionEnd hook ---

def job_argv() -> list[str]:
    package_parent = str(Path(__file__).resolve().parents[1])
    code = (f"import sys; sys.path.insert(0, {package_parent!r}); from brain.compiled import hook_main; "
            "sys.exit(hook_main(['run']))")
    return [sys.executable, "-I", "-c", code]


def _spawn(argv: list[str]) -> None:
    from . import memory
    memory._spawn(argv)


def session_end(h: Path | None = None, spawn=_spawn) -> str:
    """The SessionEnd decision: 'cleared' (compiled.on off and a compiled folder left), 'started' (the job, detached,
    unless one started less than a minute ago), or ''."""
    cfg = config.load()
    h = h or home()
    if not settings(cfg).on:
        return "cleared" if clear(h) else ""
    queued = content_dir(h) / "queued"
    try:
        if time.time() - queued.stat().st_mtime < 60:
            return ""
    except OSError:
        pass
    queued.parent.mkdir(parents=True, exist_ok=True)
    queued.write_text(_now() + "\n", encoding="utf-8")
    spawn(job_argv())
    return "started"


def _log_error(where: str, exc: BaseException) -> None:
    try:
        d = paths.ledger_dir()
        d.mkdir(parents=True, exist_ok=True)
        with (d / "errors.log").open("a", encoding="utf-8") as f:
            f.write(f"{_now()} {where}: {type(exc).__name__}: {str(exc)[:300]}\n")
    except OSError:
        pass


def hook_main(argv: list[str], stdin=None) -> int:
    """``session-end`` (the hook: decide and spawn) or ``run`` (the detached job). Never fails, prints nothing: an
    error goes to <BRAIN_HOME>/ledger/errors.log."""
    event = argv[0] if argv else "session-end"
    try:
        if event == "run":
            if settings(config.load()).on:
                run()
        else:
            stdin.read() if stdin is not None else getattr(sys.stdin, "buffer", sys.stdin).read()
            session_end()
    except BaseException as exc:  # noqa: BLE001 - a hook never breaks a session's end
        _log_error(f"compiled-{event}", exc)
    return 0
