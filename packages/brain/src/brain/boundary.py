"""The boundary between the public engine and the personal brain, file by file (wi-brain-personal-brain):
``boundary.yaml`` at the repo's root and
``brain boundary [--check] [--side S] [--readiness] [--json]`` and ``brain boundary --staged [--json]``.

Each tracked file (``git ls-files``) takes the side of the first rule whose glob matches (``**`` any folders, ``*``
and ``?`` within a name):

- ``engine``: leaves for the engine's public repo, at the rule's ``target`` (a folder ending in ``/`` receives the
  path below the glob's fixed prefix; any other target is the file's new path);
- ``personal``: stays here, the owner's content;
- ``claude``: the Claude rendering (plugin and marketplace manifests), written by ``brain render --target claude``
  once the engine has left (wi-brain-neutral-source);
- ``generated``: a view a command writes; it follows its store.

A personal or claude rule may name its ``init``: the setup wizard's step that writes the file's first version for a
new user (``brain init``, ``brain project add --template T``, ``brain render --target claude``), the PB-1 answer
(every personal configuration initialisable by a wizard); ``--side`` shows it, and wi-brain-setup-wizard builds the
steps. ``--check`` fails on a tracked file no rule classifies, an engine rule without a target, an ``init`` on an
engine or generated rule and two engine files with the same target; a rule that classifies nothing is a warning. The **readiness** of the engine side counts the terms of
config.json's ``public.deny`` found in its files (whole words, case-insensitive, ``/`` and ``\\`` alike), the files
under ``public.allow`` excepted: what has to leave the code before it can be published. ``readiness_max`` in
boundary.yaml is its ratchet (wi-brain-owner-neutral): ``--check`` fails when the readiness rises above it, and each
drop lowers it. ``brain check --public`` (brain.public) applies the same scan, and more, to a public repo before a push.

``--staged`` (wi-brain-staged-boundary-check) judges what the next commit records instead, before it exists: the files
the git index adds, copies, changes or renames against HEAD (the empty tree in a repo with no commit yet), classified
by the rules of the index's boundary.yaml, their text read from the index; it fails on a staged file no rule
classifies, a staged engine file that gains a denied term against its HEAD version, two engine files with one target
(one of them staged) and, when boundary.yaml is staged, its rules' errors. The commit guard runs the same on a
session's ``git commit`` (brain.guards, check ``public:boundary``), with what the call's git add and commit -a take
from the working tree.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import config, graph

FILE = "boundary.yaml"
SIDES = ("engine", "personal", "claude", "generated")
RULE_KEYS = {"glob", "side", "target", "init", "why"}
INIT_SIDES = ("personal", "claude")  # the sides a new user's brain starts with


class BoundaryError(ValueError):
    """A bad boundary.yaml (brain boundary exits 2)."""


@dataclass
class Rule:
    glob: str
    side: str
    target: str = ""
    why: str = ""
    regex: re.Pattern = field(default=None, repr=False)
    init: str = ""                   # the wizard step that writes the file's first version (personal, claude)

    def target_of(self, path: str) -> str:
        if not self.target.endswith("/"):
            return self.target
        prefix = re.split(r"[*?\[]", self.glob, maxsplit=1)[0]
        prefix = prefix[:prefix.rfind("/") + 1]
        return self.target + path[len(prefix):]


def glob_regex(glob: str) -> re.Pattern:
    """A glob as a regex over a /-separated path: ``**/`` any folders (none included), ``**`` anything, ``*`` and
    ``?`` within one name."""
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + r"\Z")


def load(root: Path, text: str | None = None) -> list[Rule]:
    """boundary.yaml's rules at ``root``, or those of ``text`` (the index's version of the file, for --staged)."""
    if text is None:
        f = root / FILE
        if not f.is_file():
            raise BoundaryError(f"no {FILE} at {root}")
        data = graph.load_yaml_file(f) or {}
    else:
        data = _yaml(text)
    rules = data.get("rules") if isinstance(data, dict) else None
    if not isinstance(rules, list) or not rules:
        raise BoundaryError(f"{FILE}: rules is a list of {{glob, side, target, why}}")
    out = []
    for i, r in enumerate(rules):
        where = f"{FILE}: rules[{i}]"
        if not isinstance(r, dict) or not isinstance(r.get("glob"), str) or not r["glob"]:
            raise BoundaryError(f"{where}: a mapping with a glob")
        unknown = set(r) - RULE_KEYS
        if unknown:
            raise BoundaryError(f"{where}: unknown key(s) {', '.join(sorted(unknown))} "
                                f"(known: {', '.join(sorted(RULE_KEYS))})")
        if r.get("side") not in SIDES:
            raise BoundaryError(f"{where} ({r['glob']}): side is one of {', '.join(SIDES)}")
        init = r.get("init")
        if init is not None and not (isinstance(init, str) and init.strip()):
            raise BoundaryError(f"{where} ({r['glob']}): init names the wizard step, a string")
        out.append(Rule(r["glob"], r["side"], str(r.get("target") or ""), str(r.get("why") or ""),
                        glob_regex(r["glob"]), str(init or "")))
    return out


def _yaml(text: str):
    """The first document of a boundary.yaml's ``text``."""
    try:
        docs = graph.load_yaml_all(text)
    except Exception as exc:  # noqa: BLE001 - libyaml's or PyYAML's error, whichever loaded
        raise BoundaryError(f"{FILE}: not YAML ({type(exc).__name__})") from exc
    return (docs[0] if docs else None) or {}


def readiness_max(root: Path, text: str | None = None) -> int | None:
    """boundary.yaml's ``readiness_max``: the most denied terms the engine side may hold (None: no ratchet)."""
    data = (graph.load_yaml_file((root / FILE)) if text is None else _yaml(text)) or {}
    value = data.get("readiness_max") if isinstance(data, dict) else None
    if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
        raise BoundaryError(f"{FILE}: readiness_max is a count, 0 or more")
    return value


def tracked(root: Path) -> list[str]:
    """The files git tracks under ``root``, /-separated."""
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True,
                         encoding="utf-8", timeout=30, stdin=subprocess.DEVNULL)
    if out.returncode:
        raise BoundaryError(f"git ls-files failed in {root}: {out.stderr.strip()}")
    return sorted(p for p in out.stdout.split("\0") if p)


def classify(rules: list[Rule], files: list[str]) -> dict:
    """{files: {path: (rule index or None)}, by_side: {side: [paths]}, unclassified: [paths], stale: [globs],
    errors: [...]}: the first matching rule wins."""
    hits = {}
    used = set()
    for path in files:
        idx = next((i for i, r in enumerate(rules) if r.regex.match(path)), None)
        hits[path] = idx
        if idx is not None:
            used.add(idx)
    by_side = {s: [p for p, i in hits.items() if i is not None and rules[i].side == s] for s in SIDES}
    errors = [f"{FILE}: engine rule {r.glob!r} has no target" for r in rules if r.side == "engine" and not r.target]
    errors += [f"{FILE}: {r.side} rule {r.glob!r} has an init: only {' and '.join(INIT_SIDES)} files start a new "
               f"user's brain" for r in rules if r.init and r.side not in INIT_SIDES]
    targets: dict[str, str] = {}
    for p in by_side["engine"]:
        rule = rules[hits[p]]
        if not rule.target:
            continue
        t = rule.target_of(p)
        if t in targets:
            errors.append(f"{p} and {targets[t]} both leave for {t}")
        targets[t] = p
    return {"files": hits, "by_side": by_side, "unclassified": [p for p, i in hits.items() if i is None],
            "stale": [r.glob for i, r in enumerate(rules) if i not in used], "errors": errors}


SEPARATORS = re.compile(r"[-_ ]+")
_ENDS = re.compile(r"^([-_ ]*)(.*?)([-_ ]*)$", re.S)


def term_body(term: str) -> str:
    """The regex of ``term`` without its word boundaries: case aside, ``/`` and ``\\`` alike, and its separators
    (``-``, ``_``, a space, or a run of them) in every spelling, none included (wi-brain-public-deny-derived):
    ``acme-lab`` also matches ``acme_lab``, ``Acme Lab``, ``acme - lab`` and ``acmelab``; a separator that starts or
    ends the term stays literal."""
    lead, core, tail = _ENDS.match(term.replace("\\", "/")).groups()
    parts = [re.escape(p) for p in SEPARATORS.split(core) if p]
    if not parts:
        return re.escape(term)
    return re.escape(lead) + "[-_ ]*".join(parts) + re.escape(tail)   # a run of separators too; the ends literal


def term_regex(term: str) -> re.Pattern:
    return re.compile(rf"(?i)(?<![A-Za-z0-9_]){term_body(term)}(?![A-Za-z0-9_])")


def readiness(root: Path, cfg: config.Config, files: list[str]) -> dict:
    """The denied terms (config.json public.deny) in ``files``: {terms: {category: {term: count}}, files: {path:
    {term: count}}, total, allowed: [paths skipped by public.allow], unread: [binary or unreadable paths]}."""
    terms = [(cat, t, term_regex(t)) for cat, t in config.deny_terms(cfg)]
    allow = config.allowed(cfg)
    out: dict = {"terms": {}, "files": {}, "total": 0, "allowed": [], "unread": []}
    for path in files:
        if any(glob_regex(g).match(path) for g in allow):
            out["allowed"].append(path)
            continue
        try:
            text = (root / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            out["unread"].append(path)
            continue
        for cat, term, n in count_terms(text, terms):
            out["terms"].setdefault(cat, {})[term] = out["terms"].get(cat, {}).get(term, 0) + n
            out["files"].setdefault(path, {})[term] = n
            out["total"] += n
    return out


def count_terms(text: str, terms: list[tuple[str, str, re.Pattern]]) -> list[tuple[str, str, int]]:
    """(category, term, count) of each denied term ``text`` holds (``/`` and ``\\`` alike)."""
    text = text.replace("\\", "/")
    return [(cat, term, n) for cat, term, rx in terms if (n := len(rx.findall(text)))]


def report(root: Path, cfg: config.Config | None = None) -> dict:
    """The boundary of the repo at ``root``: the classification, each engine file's target, the readiness."""
    rules = load(root)
    files = tracked(root)
    c = classify(rules, files)
    cfg = cfg or config.load(root)
    engine = {p: rules[c["files"][p]].target_of(p) for p in c["by_side"]["engine"]}
    init = {p: rules[c["files"][p]].init for s in INIT_SIDES for p in c["by_side"][s] if rules[c["files"][p]].init}
    repos = (cfg.data.get("public") or {}).get("repos") if isinstance(cfg.data.get("public"), dict) else None
    return {"root": str(root), "rules": len(rules), "files": len(files),
            "counts": {s: len(c["by_side"][s]) for s in SIDES}, "by_side": c["by_side"], "engine_targets": engine,
            "init": init,
            "engine_repo": (repos or [""])[0], "unclassified": c["unclassified"], "stale": c["stale"],
            "errors": c["errors"], "readiness": readiness(root, cfg, c["by_side"]["engine"]),
            "readiness_max": readiness_max(root), "deny_terms": len(config.deny_terms(cfg))}


def over(data: dict) -> int:
    """How many denied terms the engine side holds above readiness_max (0: none, or no ratchet)."""
    cap = data.get("readiness_max")
    return max(0, data["readiness"]["total"] - cap) if cap is not None and data["deny_terms"] else 0


# --- what a commit records (--staged, wi-brain-staged-boundary-check) ---------------------------------------------

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"   # git's empty tree: the base before the first commit
GIT_CONFIG = ("-c", "core.quotepath=off", "-c", "diff.renames=true")
STAGED_FILTER = "ACMRT"   # added, copied, modified, renamed, type changed: what the commit brings (a deletion brings none)
MAX_FILE = 1_000_000


def _git(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    out = subprocess.run(["git", "-C", str(root), *GIT_CONFIG, *args], capture_output=True, timeout=30,
                         input=stdin if stdin is not None else b"")
    if out.returncode:
        raise BoundaryError(f"git {args[0]} failed in {root}: {out.stderr.decode('utf-8', 'replace').strip()}")
    return out.stdout


def _top(root: Path) -> Path:
    try:
        return Path(_git(root, "rev-parse", "--show-toplevel").decode("utf-8").strip())
    except BoundaryError as exc:
        raise BoundaryError(f"{root}: not a git checkout") from exc


def has_head(root: Path) -> bool:
    return subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", "HEAD"], capture_output=True,
                          timeout=30, stdin=subprocess.DEVNULL).returncode == 0


def name_status(raw: bytes | str) -> list[tuple[str, str]]:
    """(path, old path) of each entry of ``git diff --name-status -z``: a rename or a copy names its source, any other
    entry itself."""
    words = (raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw).split("\0")
    out, i = [], 0
    while i < len(words) and words[i]:
        status = words[i]
        if status[:1] in "RC":
            out.append((words[i + 2], words[i + 1]))
            i += 3
        else:
            out.append((words[i + 1], words[i + 1]))
            i += 2
    return out


def staged(root: Path, head: bool | None = None) -> list[tuple[str, str]]:
    """(path, old path) of each file the next commit at ``root`` adds, copies, changes or renames: the index against
    HEAD, or before the first commit against the empty tree; a rename or a copy names its source as old path."""
    base = "HEAD" if (has_head(root) if head is None else head) else EMPTY_TREE
    return name_status(_git(root, "diff", "--cached", "--name-status", "-z", "-M", "--no-ext-diff",
                            f"--diff-filter={STAGED_FILTER}", base))


def _blobs(root: Path, specs: list[str]) -> dict[str, str | None]:
    """spec -> its text (``:path`` the index's, ``HEAD:path`` the last commit's), None when it is missing, binary or
    over MAX_FILE: one ``git cat-file --batch`` for all."""
    if not specs:
        return {}
    raw = _git(root, "cat-file", "--batch", stdin="".join(f"{s}\n" for s in specs).encode("utf-8"))
    out: dict[str, str | None] = {}
    pos = 0
    for spec in specs:
        end = raw.index(b"\n", pos)
        head = raw[pos:end].split()
        pos = end + 1
        if len(head) != 3 or not head[2].isdigit():   # missing, ambiguous
            out[spec] = None
            continue
        size = int(head[2])
        body = raw[pos:pos + size]
        pos += size + 1
        out[spec] = None if (head[1] != b"blob" or size > MAX_FILE or b"\0" in body[:8000]) else \
            body.decode("utf-8", "replace")
    return out


def _read_worktree(top: Path, path: str) -> str | None:
    try:
        p = top / path
        if p.stat().st_size > MAX_FILE:
            return None
        body = p.read_bytes()
    except OSError:
        return None
    return None if b"\0" in body[:8000] else body.decode("utf-8", "replace")


def staged_report(root: Path, cfg: config.Config | None = None, *,
                  worktree: list[tuple[str, str]] | None = None) -> dict:
    """The boundary of what the next commit at ``root`` records (the git index, added files included; a repo with no
    commit yet too): each staged file by the same rules as :func:`report`, the rules read from the index's
    boundary.yaml (the working tree's when it is not staged). ``worktree``: more (path, old path) a commit takes from
    the working tree (a git add earlier in the same call, commit -a, the paths it names: the guard's), read there.

    Errors: a staged file no rule classifies; a staged engine file holding more of a denied term (config.json
    public.deny, as the readiness counts them) than its HEAD version (its old path's, for a rename) did, the files
    under public.allow excepted; two engine files leaving for one target, when one of them is staged; and, when
    boundary.yaml itself is staged, its rules' errors."""
    top = _top(root)
    head = has_head(top)
    changed = dict(staged(top, head))
    from_tree = dict(worktree or [])
    changed.update(from_tree)
    if FILE in from_tree:
        text = _read_worktree(top, FILE)
    else:
        text = _blobs(top, [f":{FILE}"]).get(f":{FILE}")
    if text is None:
        if not (top / FILE).is_file():
            raise BoundaryError(f"no {FILE} at {top}")
        text = (top / FILE).read_text(encoding="utf-8")
    rules = load(top, text)
    cfg = cfg or config.load(top)
    paths = sorted(changed)
    index = set(tracked(top)) | set(paths)
    c = classify(rules, sorted(index))
    hits = {p: c["files"][p] for p in paths}
    by_side = {s: [p for p in paths if hits[p] is not None and rules[hits[p]].side == s] for s in SIDES}
    errors = [e for e in c["errors"] if FILE in changed and e.startswith(f"{FILE}: ")]   # its rules', when staged
    errors += [e for e in c["errors"] if not e.startswith(f"{FILE}: ")   # two engine files, one target
               and any(e.startswith(f"{p} and ") or f" and {p} both leave for " in e for p in paths)]
    allow = [glob_regex(g) for g in config.allowed(cfg)]
    engine = [p for p in by_side["engine"] if not any(rx.match(p) for rx in allow)]
    # the derived terms read the registries (most of a second): only for a commit that brings an engine file
    terms = [(cat, t, term_regex(t)) for cat, t in config.deny_terms(cfg)] if engine else []
    blob_specs = [f":{p}" for p in engine if p not in from_tree]
    blob_specs += [f"HEAD:{changed[p]}" for p in engine] if head else []
    blob_specs += [f"HEAD:{FILE}"] if head and FILE in changed else []
    blobs = _blobs(top, blob_specs) if terms else {}
    was_engine = _engine_at_head(top, rules, blobs, changed, engine) if head and terms else set()
    denied: dict[str, dict[str, list[int]]] = {}
    unread = []
    for p in engine if terms else []:
        new = _read_worktree(top, p) if p in from_tree else blobs.get(f":{p}")
        if new is None:
            unread.append(p)
            continue
        old = blobs.get(f"HEAD:{changed[p]}") if p in was_engine else None   # a file new to the engine side: all
        before = {term: n for _, term, n in count_terms(old or "", terms)}
        rose = {term: [n, before.get(term, 0)] for _, term, n in count_terms(new, terms) if n > before.get(term, 0)}
        if rose:
            denied[p] = rose
    return {"root": str(top), "staged": len(paths), "head": head, "renamed": {p: o for p, o in changed.items()
                                                                               if o != p},
            "counts": {s: len(by_side[s]) for s in SIDES}, "by_side": by_side,
            "unclassified": [p for p in paths if hits[p] is None], "errors": errors, "denied": denied,
            "unread": unread, "deny_terms": len(terms)}


def _engine_at_head(top: Path, rules: list[Rule], blobs: dict, changed: dict[str, str],
                    engine: list[str]) -> set[str]:
    """The staged engine files whose HEAD version (their old path's) was on the engine side already, by HEAD's rules
    (the index's when boundary.yaml is not staged): only those count their terms at HEAD, so a personal file moved or
    reclassified to the engine side brings every term it holds."""
    if FILE in changed:
        text = blobs.get(f"HEAD:{FILE}")
        try:
            rules = load(top, text) if text is not None else []
        except BoundaryError:
            rules = []
    out = set()
    for p in engine:
        i = next((k for k, r in enumerate(rules) if r.regex.match(changed[p])), None)
        if i is not None and rules[i].side == "engine":
            out.add(p)
    return out


def staged_errors(data: dict) -> list[str]:
    """The refusals of :func:`staged_report`, one line each, without the ``error: `` prefix."""
    out = [f"{p}: no rule of {FILE} classifies it (add one: engine, personal, claude or generated)"
           for p in data["unclassified"]]
    out += list(data["errors"])
    out += [f"{p}: the engine side gains " + ", ".join(f"{t!r} ({n}, {was} at HEAD)" for t, (n, was) in hits.items())
            + " of config.json public.deny: take it out, or classify the file personal"
            for p, hits in data["denied"].items()]
    return out


def render_staged(data: dict) -> list[str]:
    c = data["counts"]
    sides = [f"{s} {c[s]}" for s in SIDES if c[s]]
    sides += [f"unclassified {len(data['unclassified'])}"] if data["unclassified"] else []
    lines = [f"{FILE}, staged: {data['staged']} file(s) the commit records"
             + (f" ({', '.join(sides)})" if sides else "")
             + ("" if data["head"] else ", no commit yet")]
    lines += [f"  renamed: {o} -> {p}" for p, o in sorted(data["renamed"].items())]
    if data["unread"]:
        lines.append(f"  not read (binary or over 1 MB): {', '.join(data['unread'])}")
    errors = staged_errors(data)
    lines += [f"error: {e}" for e in errors]
    lines.append(f"refused: {len(errors)} error(s); the commit would cross the boundary" if errors else "green")
    return lines


def render(data: dict, *, side: str = "", detail: bool = False) -> list[str]:
    if side:
        files = data["by_side"][side]
        return [f"{p} -> {data['engine_targets'][p]}" if side == "engine" else
                f"{p}  (init: {data['init'][p]})" if p in data["init"] else p for p in files] or [f"(no {side} file)"]
    c = data["counts"]
    started = sum(1 for p in data["by_side"]["personal"] if p in data["init"])
    lines = [f"{FILE}: {data['files']} tracked file(s), {data['rules']} rule(s)",
             f"  engine     {c['engine']:4}  leave for the engine's repo"
             + (f" ({data['engine_repo']})" if data["engine_repo"] else ""),
             f"  personal   {c['personal']:4}  stay here ({started} with an init: the setup wizard writes their first "
             f"version)",
             f"  claude     {c['claude']:4}  the Claude rendering (brain render --target claude writes it)",
             f"  generated  {c['generated']:4}  views written by a command"]
    r = data["readiness"]
    cap = data.get("readiness_max")
    if not data["deny_terms"]:
        lines.append("readiness: no public.deny in config.json, nothing measured")
    elif not r["total"]:
        lines.append(f"readiness: no denied term in the engine side ({data['deny_terms']} term(s) of config.json)"
                     + (f", readiness_max {cap}" if cap is not None else ""))
    else:
        per = ", ".join(f"{t} {n}" for cat in config.DENY for t, n in sorted(r["terms"].get(cat, {}).items(),
                                                                            key=lambda kv: -kv[1]))
        lines.append(f"readiness: {r['total']} denied term(s) in {len(r['files'])} engine file(s): {per}"
                     + (f" (readiness_max {cap})" if cap is not None else ""))
        if detail:
            lines += [f"  {p}: " + ", ".join(f"{t} {n}" for t, n in sorted(hits.items(), key=lambda kv: -kv[1]))
                      for p, hits in sorted(r["files"].items(), key=lambda kv: -sum(kv[1].values()))]
    if r["allowed"]:
        lines.append(f"  excepted by public.allow: {', '.join(r['allowed'])}")
    lines += [f"error: {p}: no rule of {FILE} classifies it (add one: engine, personal, claude or generated)"
              for p in data["unclassified"]]
    lines += [f"error: {e}" for e in data["errors"]]
    if over(data):
        lines.append(f"error: the engine side holds {r['total']} denied term(s), {over(data)} over readiness_max "
                     f"{cap} of {FILE}: take them out (the owner and the personal names come from config.json, "
                     "brain.config), see brain boundary --readiness")
    lines += [f"warning: rule {g!r} classifies no tracked file" for g in data["stale"]]
    return lines


def main(root: Path, *, check: bool = False, side: str = "", detail: bool = False, as_json: bool = False,
         staged_only: bool = False) -> int:
    if staged_only:   # always a check: a pre-commit hook's exit code
        try:
            data = staged_report(root)
        except BoundaryError as exc:
            print(f"brain boundary: {exc}")
            return 2
        print(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) if as_json else
              "\n".join(render_staged(data)))
        return 1 if staged_errors(data) else 0
    try:
        data = report(root)
    except BoundaryError as exc:
        print(f"brain boundary: {exc}")
        return 2
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True))
    else:
        print("\n".join(render(data, side=side, detail=detail)))
    return 1 if check and (data["unclassified"] or data["errors"] or over(data)) else 0
