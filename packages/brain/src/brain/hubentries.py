"""The hubs' addresses (brain.hubentries; ``brain modules --entries``): where a person opens each realisation of the
module registry that has a page. Zero token, nothing probed.

A realisation (``realized_by``, brain.modulemap) names its page by its ``entry``: ``{stack: <name>}``, the page of a
stack of projects.yaml, or ``{url: <URL>}``, with an optional ``label``. The registry names, the stacks address: a
stack's own page is its ``open`` key (brain.stacks; ``health`` stays for probes), so a port is written once.

An address is ``http://127.0.0.1``, ``http://localhost`` (any port) or ``https://``, with no user or password in it:
a menu turns it into a link, so another scheme (``javascript:``, ``file:``), or plain http to another host, is refused
(:func:`url_problem`). A refusal never repeats the value, which may hold a credential.

:func:`document` is what ``--json`` prints, the output contract ``modules-entries`` (:data:`V`, :data:`KEYS`): the
entries in the registry's order, then the realisations' order. One that has no address (an unknown stack, a stack with
no ``open``, a refused URL, a malformed entry, stacks that do not load) keeps its line, its ``url`` null and a
``problem`` that says why: a reader shows it, the engine never drops it. A retired realisation has no page left, and is
not listed. A projects.yaml that is no YAML stops this command like every other one, before any entry is read.

``brain modules --check`` refuses an entry wrong by itself (:func:`check_entry`); ``brain check --all`` a stack's
``open`` (:func:`open_problems`). Whether an entry's stack exists is said by ``--entries`` alone: the other forms of
``brain modules`` never read the stacks.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

V = 1
KEYS = {"document": ("v", "entries"),
        "entry": ("module", "name", "brick", "project", "label", "url", "stack"),
        "unresolved": ("problem",)}   # beside an entry's keys, only when its url is null
LOOPBACK = ("127.0.0.1", "localhost")   # the hosts plain http may name
URL_CHARS = re.compile(r"[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+")   # RFC 3986's: no space, quote, < > or backslash


def url_problem(url) -> str:
    """Why ``url`` is no address a person may be sent to, '' when it is one. The value itself is never repeated."""
    if not isinstance(url, str) or not url:
        return "the URL is not a text"
    if not URL_CHARS.fullmatch(url):
        return "the URL holds a character a URL cannot (a space, a double quote, a backslash, an accent...)"
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port   # .port raises on one that is no number
    except ValueError:
        return "the URL is malformed"
    if "@" in parts.netloc:
        return "the URL holds credentials (user@host): never in an address"
    if not host or parts.scheme not in ("http", "https"):
        return "the URL is not http://127.0.0.1, http://localhost or https://"
    if parts.scheme == "http" and host not in LOOPBACK:
        return "the URL is plain http to another host than 127.0.0.1 or localhost: https:// only"
    return ""


def _is_stack_name(value) -> bool:
    from . import stacks
    return isinstance(value, str) and bool(stacks.NAME.fullmatch(value))


def _target_problem(entry: dict) -> str:
    """Why a mapping is no entry by itself: neither a stack nor a url, both, or one of the wrong shape."""
    given = [k for k in ("stack", "url") if k in entry]
    if len(given) != 1:
        return "the entry names " + ("both a stack and a url: one of them" if given else "neither a stack nor a url")
    if given == ["url"]:
        return url_problem(entry["url"])
    return "" if _is_stack_name(entry["stack"]) else ("the entry's stack is not a stack's name (lowercase letters, "
                                                      "digits, '.', '_' and '-')")


def check_entry(where: str, realisation: dict) -> list[str]:
    """What ``brain modules --check`` refuses in a realisation's ``entry`` beyond its schema (its types and unknown
    keys are the schema's to say)."""
    entry = realisation.get("entry")
    if not isinstance(entry, dict):
        return []
    if any(k in entry and not (isinstance(entry[k], str) and entry[k]) for k in ("stack", "url")):
        return []   # a wrong type or an empty text: the schema's line
    why = _target_problem(entry)
    return [f"{where}: entry: {why}"] if why else []


class _Stacks:
    """projects.yaml's stacks, loaded at the first entry that names one, once."""

    def __init__(self, root: Path | None):
        self.root: Path | None = root
        self.found: dict | None = None
        self.error = ""

    def _load(self) -> dict:
        from . import graph, stacks
        if self.found is None:
            try:
                self.found = stacks.load(self.root)
            except (stacks.StackError, OSError, TypeError, ValueError, graph._yaml().YAMLError) as exc:
                self.found, self.error = {}, " ".join(str(exc).split())
        return self.found

    def address(self, name: str) -> tuple[str | None, str]:
        """(the URL a person opens for the stack ``name``, '') or (None, why there is none)."""
        s = self._load().get(name)
        if self.error:
            return None, f"stack {name}: the stacks do not load: {self.error}"
        if s is None:
            return None, f"stack {name} is declared by no project of projects.yaml{self._elsewhere()}"
        if s.open is None:
            return None, f"stack {name} ({s.project}) has no open, the URL a person opens"
        why = url_problem(s.open)
        return (None, f"stack {name} ({s.project}): open: {why}") if why else (s.open, "")

    def _elsewhere(self) -> str:
        from . import stacks
        away = stacks.uncloned(self.root)
        return f" read here (not on this machine: {', '.join(away)})" if away else ""


def _text(*values) -> str:
    """The first of ``values`` that is a text with something in it, on one line; '' when none is."""
    return next((" ".join(v.split()) for v in values if isinstance(v, str) and v.strip()), "")


def _entry(m: dict, r: dict, known: _Stacks) -> dict:
    """One line of the document: the module, its realisation, the address or the problem."""
    entry = r["entry"]
    body = entry if isinstance(entry, dict) else {}
    stack = body["stack"] if _is_stack_name(body.get("stack")) else None   # never echoed when it is no name
    why = _target_problem(entry) if isinstance(entry, dict) else "the entry is not a mapping (stack or url, label)"
    url = None
    if not why:
        url, why = known.address(stack) if stack else (body["url"], "")
    name = str(m.get("name") or "")
    out = {"module": str(m["id"]), "name": name, "brick": str(m.get("brick") or ""),
           "project": str(r.get("project") or ""),
           "label": _text(body.get("label"), r.get("what"), name, str(m["id"])), "url": url, "stack": stack}
    return {**out, "problem": why} if why else out


def document(store: Path, root: Path | None = None, brick: str | None = None) -> dict:
    """``brain modules --entries --json``: every entry of the registry ``store`` reads, or of its ``brick``; a brick
    no module of the registry has is an error (SystemExit), never an empty list."""
    from . import modulemap, modules
    reg = modules.registry(store, root) or []
    if brick is not None:
        bricks = sorted({str(m.get("brick")) for m in reg if m.get("brick")})
        if brick not in bricks:
            raise SystemExit(f"brain modules --entries: no module of brick {brick!r} in {modules.REGISTRY} "
                             f"(bricks: {', '.join(bricks) or 'none'})")
        reg = [m for m in reg if str(m.get("brick")) == brick]
    known = _Stacks(root)
    return {"v": V, "entries": [_entry(m, r, known) for m in reg for r in modulemap._live(m) if "entry" in r]}


def lines(doc: dict) -> list[str]:
    """The document as text: one line per entry, its address or its problem."""
    out = []
    for e in doc["entries"]:
        where = f"{e['url']}" + (f"  (stack {e['stack']})" if e["stack"] else "")
        out.append(f"{e['module']} {e['name']} ({e['project']}): {e['label']}  "
                   + (where if e["url"] else f"no address: {e['problem']}"))
    return out or ["no entry: no realisation of the registry names its page (docs/modules.md, « The entries »)"]


def open_problems(root: Path | None) -> list[str]:
    """``brain check --all``: the stacks whose ``open`` is refused (a registry that does not load is said by the
    stacks' own check)."""
    from . import stacks
    try:
        reg = stacks.load(root)
    except stacks.StackError:
        return []
    found = [(s, url_problem(s.open)) for s in reg.values() if s.open is not None]
    return [f"stacks: stack {s.name!r} ({s.project}): open: {why}" for s, why in found if why]
