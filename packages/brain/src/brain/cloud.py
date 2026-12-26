"""The Claude projects kept on the courier's branch, and whether one can be closed on an account and resumed on another
(wi-brain-claude-projects-sync). A project in the cloud is a workbench: each of its threads keeps a note on that branch,
and the project itself records, before it is closed, what is still missing there. This module reads both and writes
nothing: only the project can see its unpushed code and its files, so only it can say « ready ».

**What it reads**, under the folder config.json ``coordination.courier.projects`` names, as last fetched
(:data:`brain.courier.REF`):

- ``format.json``, ``brain.cloud-projects/v1``: how the notes are written, so that they stay in their owner's
  language. ``threads`` (the folder of a project's notes), ``fields`` (``updated``, ``state``, ``waits``: the labels of a note's ``- **Label** : value`` lines), ``done`` (the
  state of a finished thread), ``none`` (the word for nothing) and ``sentences`` (``start``, ``close``, ``resume``: what
  the owner pastes in the project's chat, ``{project}`` standing for its name).
- ``<project>/closing.json``, ``brain.closing/v1``: ``state`` (``closing``, ``ready``, ``resumed``), ``at``,
  ``threads`` (how many the project counted), ``missing`` (what kept it from being ready) and ``checked`` (each page it
  read, with the start of its sha256: a page changed, added or removed since is a change, whatever its date).

**What it is worth.** The branch is not signed (brain.courier): whoever may push there can write these files. So a
sentence is shown for the owner to read and paste, never sent, and a text is screened of what a terminal acts on.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

from . import courier, stream, termtext

V = 1
LAYOUT, CLOSING = "format.json", "closing.json"
LAYOUT_KEYS = ("v", "threads", "fields", "done", "none", "sentences")
CLOSING_KEYS = ("v", "state", "at", "threads", "missing", "checked")
FIELDS = ("updated", "state", "waits")
SENTENCES = ("start", "close", "resume")
STATES = ("closing", "ready", "resumed")
SENTENCE_MAX, MISSING_MAX, TEXT_MAX = 500, 200, 300   # a sentence, how many lines and how long each
STAMP = re.compile(r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d)(?::\d\d)?(?: UTC|Z)")


class CloudError(Exception):
    """What keeps the projects from being read, in words for the owner."""


def folder(cfg_data: dict | None) -> str:
    """The projects' folder on the courier's branch; '' when config.json declares none."""
    if not courier.settings(cfg_data)[0]:
        return ""
    top = cfg_data["coordination"]["courier"].get("projects")
    return top if isinstance(top, str) and courier.FOLDER_RE.fullmatch(top) else ""


def _json(blob: bytes | None) -> dict:
    try:
        got = json.loads((blob or b"").decode("utf-8"))
    except (ValueError, RecursionError):
        return {}
    return got if isinstance(got, dict) else {}


def _text(value, most: int = TEXT_MAX) -> str:
    """One line a terminal shows as it is; '' for what is no text."""
    line = termtext.visible(" ".join(value.split())) if isinstance(value, str) else ""
    return line if len(line) <= most else line[:most - 1] + "…"


def layout(blob: bytes | None) -> dict:
    """``format.json``, checked; CloudError when it is absent, newer or not whole."""
    d = _json(blob)
    if not d:
        raise CloudError(f"the branch holds no readable {LAYOUT}: its projects' notes cannot be read")
    if d.get("v") != V:
        raise CloudError(f"{LAYOUT} is v{d.get('v')!r}, this engine reads v{V}: update the engine")
    fields, said = d.get("fields"), d.get("sentences")
    ok = (isinstance(d.get("threads"), str) and courier.FOLDER_RE.fullmatch(d["threads"])
          and all(isinstance(d.get(k), str) and d[k] for k in ("done", "none"))
          and isinstance(fields, dict) and all(isinstance(fields.get(k), str) and fields[k] for k in FIELDS)
          and isinstance(said, dict) and all(isinstance(said.get(k), str) and "{project}" in said[k]
                                             and len(said[k]) <= SENTENCE_MAX and not termtext.odd(said[k])
                                             for k in SENTENCES))
    if not ok:
        raise CloudError(f"{LAYOUT} does not follow brain.cloud-projects/v{V}")
    return d


def _when(text: str) -> str:
    """The minute a date names, ``YYYY-MM-DDTHH:MMZ``; '' for none."""
    m = STAMP.search(text or "")
    return f"{m[1]}T{m[2]}Z" if m else ""


def _fields(text: str) -> dict[str, str]:
    return {m[1]: m[2].strip() for m in re.finditer(r"^- \*\*([^*\n]+)\*\* ?: ?(.*)$", text, re.M)}


def _note(blob: bytes | None, lay: dict) -> dict:
    text = (blob or b"").decode("utf-8", "replace").replace("\r\n", "\n")
    f, names = _fields(text), lay["fields"]
    waits = f.get(names["waits"], "")
    return {"title": _text(text.split("\n", 1)[0].removeprefix("# ")), "state": _text(f.get(names["state"], "")),
            "waits": "" if waits.strip(" .").lower() == lay["none"].lower() else _text(waits),
            "updated": _when(f.get(names["updated"], "")) or None}


def _closing(blob: bytes | None) -> dict | None:
    """The project's own record; None when it has none. One this engine cannot read says so, and is never « ready »."""
    if blob is None:
        return None
    d = _json(blob)
    at, missing = _when(d.get("at") if isinstance(d.get("at"), str) else ""), d.get("missing")
    checked = d.get("checked")
    if (d.get("v") != V or d.get("state") not in STATES or not at or not isinstance(missing, list)
            or not isinstance(checked, dict)):
        return {"state": "unreadable", "at": None, "threads": None, "missing": [], "checked": {}}
    return {"state": d["state"], "at": at, "threads": d["threads"] if type(d.get("threads")) is int else None,
            "missing": [t for t in map(_text, missing[:MISSING_MAX]) if t], "checked": checked}


def digest(blob: bytes | None) -> str:
    """What ``checked`` holds of a page: the first 16 characters of its sha256."""
    return hashlib.sha256(blob or b"").hexdigest()[:16]


def read(st: stream.Store, cfg_data: dict | None) -> dict:
    """{"sentences", "projects": [{"project", "threads", "closing", "changed"}]} from the branch as last fetched."""
    top = folder(cfg_data)
    if not top:
        raise CloudError("no folder of Claude projects is declared (config.json coordination.courier.branch and "
                         ".projects)")
    files = dict(stream.blobs(st, courier.REF, f"{top}/"))
    if not files:
        raise CloudError("the branch was never read here, or holds no project: add --fetch")
    lay = layout(files.get(f"{top}/{LAYOUT}"))
    found: dict[str, dict] = {}
    for path, blob in files.items():
        name, _, rest = path[len(top) + 1:].partition("/")
        if not rest or not courier.PROJECT_RE.fullmatch(name):
            continue
        p = found.setdefault(name, {"project": name, "threads": [], "closing": None, "changed": [], "_pages": {}})
        p["_pages"][rest] = blob
        if rest == CLOSING:
            p["closing"] = _closing(blob)
        elif rest.startswith(f"{lay['threads']}/") and rest.endswith(".md") and rest.count("/") == 1:
            p["threads"].append({"name": _text(rest[len(lay["threads"]) + 1:-3]), **_note(blob, lay)})
    for p in found.values():
        pages = p.pop("_pages")
        for t in p["threads"]:
            t["done"] = t["state"] == lay["done"]
        checked = p["closing"].pop("checked") if p["closing"] else {}
        if checked or (p["closing"] or {}).get("state") == "ready":   # what changed since is not in what it checked
            now = {f: digest(blob) for f, blob in pages.items()
                   if f in checked or f.startswith(f"{lay['threads']}/")}
            p["changed"] = [_text(f) for f in sorted({*now, *checked}) if now.get(f) != checked.get(f)]
    return {"sentences": {k: lay["sentences"][k] for k in SENTENCES}, "projects": [found[k] for k in sorted(found)]}


def ready(p: dict) -> bool:
    """Whether the project said it can be closed, and nothing was written since."""
    return bool(p["closing"]) and p["closing"]["state"] == "ready" and not p["changed"]


def sentence(got: dict, what: str, project: str) -> str:
    """What the owner pastes to ``start``, ``close`` or ``resume`` this project."""
    if not courier.PROJECT_RE.fullmatch(project):
        raise CloudError(f"{project!r}: a project's name is in lower case, digits and dashes, 40 characters at most")
    return got["sentences"][what].replace("{project}", project)


def age(at: str | None, now: datetime | None = None) -> str:
    """How old a minute of :func:`_when` is, in a few words."""
    if not at:
        return "no date"
    t = (now or datetime.now(timezone.utc)) - datetime.strptime(at, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
    minutes = max(0, int(t.total_seconds() // 60))
    if minutes < 90:
        return f"{minutes} min ago"
    return f"{minutes // 60} h ago" if minutes < 48 * 60 else f"{minutes // 1440} days ago"
