"""Append-only edits of a project's markdown logs: ``brain journal add`` (notes/journal.md) and ``brain adr new``
(notes/decisions.md), and the text I/O that keeps a file's line endings and replaces it in one step (:func:`write`),
used by every brain edit; their dated sections read back for ``brain journal last`` and ``brain adr show``
(brain.reads).

A file keeps its line endings (a CRLF checkout stays CRLF) and only grows: each write checks that the old text, less
its trailing blank lines, is a prefix of the new one. A line that matches a secret pattern is refused.

A log whose fragments' folder exists (``notes/journal/`` beside ``notes/journal.md``, research_graph.fragments) is
written one file per entry instead: ``brain journal add`` and ``brain adr new`` add a fragment and never touch the
legacy file, so two PRs never write the same lines. Every reader goes through :func:`log_text` (the whole log as one
text, both forms) or :func:`log_sections` (its dated sections, each with its id and its file), never the legacy file
alone.
"""

from __future__ import annotations

import contextlib
import errno
import os
import re
import secrets as _secrets
import stat
import sys
import textwrap
from datetime import date, datetime, timezone
from pathlib import Path

from research_graph import fragments as frags

from . import actions, secretscan, shutdown, stateio

WIDTH = 118
_DAY_RE = re.compile(r"^## (\d{4}-\d{2}-\d{2})\b")
_HEADING_RE = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s*[—:\-]*\s*(.*?)\s*$")  # research_graph.sync's ADR heading
_LIST_RE = re.compile(r"^(\s*)([-*]|\d+\.)\s+(.*)$")
ADR_SUFFIX_RE = re.compile(r"\s*\((?:ADR|SDR)\)\s*$")
DDR_ID_RE = re.compile(r"^ddr-[A-Za-z0-9_.-]+$")   # an answered DDR a REVERSAL may supersede (brain.pins)


class NotesError(Exception):
    pass


def read(path: Path) -> tuple[str, str]:
    """(the text with LF line ends, the file's newline: CRLF when it has any, else LF)."""
    raw = path.read_bytes().decode("utf-8")
    return raw.replace("\r\n", "\n"), ("\r\n" if "\r\n" in raw else "\n")


# A disk that takes no more, or fails: a write in place would be cut there too. Any other refusal to replace a file (a
# reader holds it open, on Windows; its folder takes no new file; it is mounted by itself, in a container; its name
# leaves no room for a longer one) says nothing of writing over it.
_DISK = frozenset({errno.ENOSPC, errno.EDQUOT, errno.EFBIG, errno.EIO})


def write(path: Path, text: str, nl: str = "\n", in_place: bool = False) -> None:
    """``text`` into ``path``, its lines ended by ``nl``, in one step (brain.stateio.write_atomic): a write refused, cut
    or interrupted leaves the file as it was. A symbolic link is written through, and the file keeps its mode and its
    group. One that cannot be replaced, or whose replacement would be another file (:func:`_replaceable`), is written in
    place, at once: what another program saved while we waited would be lost under a text that does not hold it. So is
    any file with ``in_place``, for a folder whose readers watch its own time, which a move changes."""
    path = Path(os.path.realpath(path)) if path.is_symlink() else path
    text = text.replace("\n", nl)
    old = False if in_place else _replaceable(path)
    if old is not False:
        try:
            with shutdown.critical():   # the new file and its group: a signal waits for both
                stateio.write_atomic(path, text, keep_mode=True, tries=1)
                if old and os.name != "nt" and path.stat().st_gid != old.st_gid:
                    with contextlib.suppress(OSError):
                        os.chown(path, -1, old.st_gid)
            return
        except OSError as exc:
            if exc.errno in _DISK:
                raise
    _in_place(path, text.encode("utf-8"))
    if old is not False:   # Windows: a program that held the new file open kept it from being moved, then removed
        with contextlib.suppress(OSError):
            stateio._unlink(stateio.temporary(path))


def _replaceable(path: Path) -> os.stat_result | None | bool:
    """The stat of the file a new one may take the place of, None when there is none yet. False when ``path`` is to be
    written as it is: a file of another user, of a group this one is not in, with an access list (its own, or one its
    folder gives to each new file) or several names, no regular file; or one the plain write refuses, and says why (a
    folder that is not there, a read-only file)."""
    try:
        st = path.lstat()
    except FileNotFoundError:
        return None if path.parent.is_dir() else False
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1 or not os.access(path, os.W_OK):
        return False
    if os.name != "nt" and (st.st_uid != os.geteuid() or st.st_gid not in (os.getegid(), *os.getgroups())):
        return False
    if hasattr(os, "listxattr"):   # Linux
        for held, name in ((path, "system.posix_acl_access"), (path.parent, "system.posix_acl_default")):
            with contextlib.suppress(OSError):
                if name in os.listxattr(held):
                    return False
    return st


def _in_place(path: Path, data: bytes) -> None:
    """``data`` written over ``path``; its old content is put back when the write is cut short. What holds anything but
    the start of ``data`` then, or was refused as it opened, is another writer's: left."""
    old = path.read_bytes() if path.is_file() and os.access(path, os.R_OK) else None
    with shutdown.critical():
        try:
            path.write_bytes(data)
        except BaseException as exc:
            if old is None or isinstance(exc, OSError) and exc.filename is not None:   # open() names its file
                raise
            try:
                if data.startswith(path.read_bytes()):
                    path.write_bytes(old)
            except OSError as left:
                print(f"brain: {path}: cut short, and not put back ({left.strerror or left})", file=sys.stderr)
            raise


def _append(path: Path, old: str, new: str, nl: str) -> None:
    if not new.startswith(old.rstrip()):
        raise NotesError(f"{path}: the edit would change existing lines; nothing written")
    hits = secretscan.scan_lines(new[len(old.rstrip()):])
    if hits:
        raise NotesError(f"{path}: line(s) matching a secret pattern ({', '.join(n for _, n in hits)}); nothing "
                         "written")
    write(path, new, nl)


def _group(text: str) -> list[tuple[str | None, str]]:
    """The blocks of a text, as (lead, body): a list line (``- x``, ``1. x``, indented or not) starts a block led by
    its marker; an unmarked line continues the block before it (a hard-wrapped paragraph or bullet), else starts a
    paragraph (lead ''); a blank line ends a block; code, table, quote and heading lines are kept (lead None)."""
    blocks: list[list] = []
    cur: list | None = None
    code = False
    for line in text.split("\n"):
        s = line.rstrip()
        if s.lstrip().startswith("```"):
            code = not code
        if code or s.lstrip().startswith("```") or s.startswith(("|", ">", "#")):
            blocks.append([None, s])
            cur = None
        elif not s.strip():
            cur = None
        elif _LIST_RE.match(s):
            m = _LIST_RE.match(s)
            cur = [f"{m.group(1)}{m.group(2)} ", m.group(3)]
            blocks.append(cur)
        elif cur is not None:
            cur[1] += " " + s.strip()
        else:
            cur = ["", s.strip()]
            blocks.append(cur)
    return [(b[0], b[1]) for b in blocks]


def _fill(body: str, lead: str, width: int) -> list[str]:
    return textwrap.wrap(body, width, initial_indent=lead, subsequent_indent=" " * len(lead),
                         break_long_words=False, break_on_hyphens=False) or [lead.rstrip()]


def wrap(lines: list[str], width: int = WIDTH) -> list[str]:
    """Markdown list lines, one or more per item of ``lines``: a paragraph becomes a bullet, bullets and numbered lines
    stay so; each is re-wrapped at ``width`` with its continuation indented under its text."""
    out: list[str] = []
    for text in lines:
        for lead, body in _group(str(text)):
            out += [body] if lead is None else _fill(body, lead or "- ", width)
    return out


def bullets(text: str) -> str:
    """The lines of a file or of stdin, one bullet each: ``- `` before each unmarked line that starts at the margin,
    where :func:`wrap` would join them into one. An indented line, or one after a list line of the file's own, still
    continues it (a hard-wrapped bullet); code, table, quote and heading lines are kept."""
    out, code, listed = [], False, False
    for line in text.splitlines():
        fence = line.lstrip().startswith("```")
        kept = code or fence or line.startswith(("|", ">", "#"))
        if fence:
            code = not code
        if kept or not line.strip():
            listed = False
        elif _LIST_RE.match(line):
            listed = True
        elif not listed and not line[0].isspace():
            line = f"- {line}"
        out.append(line)
    return "\n".join(out)


# --- journal ---

def last_day(text: str) -> str | None:
    """The date of the last dated entry (``## YYYY-MM-DD — ...``) of a journal."""
    days = [m.group(1) for m in map(_DAY_RE.match, text.splitlines()) if m]
    return days[-1] if days else None


def journal_add(path: Path, lines: list[str], title: str = "", day: str | None = None,
                width: int = WIDTH) -> str:
    """Append to a journal. With a title: a new entry ``## <day> — <title>`` and its lines. Without: the lines go at
    the end of the day's entry, which must be the journal's last. Returns what was done ('entry' or 'lines').
    A journal with fragments (:func:`fragmented`) gets a new fragment: the entry, or its lines as a continuation of
    the day's last entry (:func:`journal_fragment`)."""
    day = day or date.today().isoformat()
    if fragmented(path):
        return journal_fragment(path, lines, title, day, width)[0]
    if not path.is_file():
        raise NotesError(f"{path}: no journal here")
    old, nl = read(path)
    body = wrap(lines, width)
    base = old.rstrip() + "\n"
    if title:
        new = base + f"\n## {day} — {' '.join(title.split())}\n" + ("\n" + "\n".join(body) + "\n" if body else "")
        what = "entry"
    else:
        if not body:
            raise NotesError("journal add: nothing to add (give lines, or --title for a new entry)")
        last = last_day(old)
        if last != day:
            raise NotesError(f"{path.name}: the last entry is {last or 'none'}, not {day}: give --title to start "
                             f"the {day} entry")
        new = base + "\n".join(body) + "\n"
        what = "lines"
    _append(path, old, new, nl)
    return what


# --- fragments: one file per entry (research_graph.fragments) ---

def fragmented(path: Path) -> bool:
    """The log is written as fragments: its folder (``notes/journal/`` for ``notes/journal.md``) exists."""
    return frags.enabled(path)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")   # two writes in a second keep their order


def _create(path: Path, text: str, nl: str = "\n") -> None:
    """Write a new fragment whole or not at all: a temporary file beside it, then linked to its name, which must be
    free (two writers never share a fragment); a line matching a secret pattern is refused."""
    hits = secretscan.scan_lines(text)
    if hits:
        raise NotesError(f"{path}: line(s) matching a secret pattern ({', '.join(n for _, n in hits)}); nothing "
                         "written")
    if path.exists():
        raise NotesError(f"{path}: already exists; nothing written")
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(text.replace("\n", nl).encode("utf-8"))
    try:
        try:
            os.link(tmp, path)
        except FileExistsError:
            raise NotesError(f"{path}: already exists; nothing written") from None
        except OSError:   # a file system without hard links: the name was free a moment ago
            os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _unique(base: str, taken: set[str]) -> str:
    """``base``, else ``base-1``, ``base-2``...: research_graph sync's id for a repeated heading."""
    if base not in taken:
        return base
    n = 1
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


def _newline(path: Path) -> str:
    return read(path)[1] if path.is_file() else "\n"


def _merged(path: Path) -> set[str]:
    """The ids of the journal's entries the default branch holds, as last fetched, seen from another branch: another
    stream's work, or an earlier PR's. Empty on the default branch itself, and where git names none."""
    from . import claims   # which reads a log through this module
    at = path.parent
    try:
        ref = claims.default_ref(at)
    except claims.ClaimError:
        return set()
    if actions.git(at, "rev-parse", "--abbrev-ref", "HEAD") == ref.partition("/")[2]:
        return set()
    names = actions.git(at, "ls-tree", "-r", "--name-only", ref, "--", f"{frags.folder(path).name}/").splitlines()
    legacy = actions.git(at, "show", f"{ref}:./{path.name}")
    return {Path(n).stem for n in names} | {e["id"] for e in adr_entries(legacy, "journal")}


def own_entry(path: Path, day: str) -> dict | None:
    """The entry a line of ``day`` continues in a journal kept as fragments: the last of the day, less those the
    default branch holds already when this is another branch (:func:`_merged`); None when there is none."""
    found = [s for s in log_sections(path, "journal") if s["day"] == day]
    merged = _merged(path) if found else set()
    return next((s for s in reversed(found) if s["id"] not in merged), None)


def journal_fragment(path: Path, lines: list[str], title: str, day: str, width: int = WIDTH) -> tuple[str, Path]:
    """A journal's new fragment: with a title, the entry ``journal-<day>-<slug>``; without, the lines as a
    continuation of the day's last entry (:func:`own_entry`: never one another stream merged). Returns ('entry' or
    'lines', its file)."""
    body = wrap(lines, width)
    secs = log_sections(path, "journal")
    meta = {"format": str(frags.FORMAT), "kind": "journal", "at": _now()}
    if title:
        title = " ".join(title.split())
        fid = _unique(f"journal-{day}-{actions.slug(title)}", {s["id"] for s in secs})
        text = f"## {day} — {title}\n" + ("\n" + "\n".join(body) + "\n" if body else "")
        what = "entry"
    else:
        if not body:
            raise NotesError("journal add: nothing to add (give lines, or --title for a new entry)")
        if not secs or secs[-1]["day"] != day:
            raise NotesError(f"{path.name}: the last entry is {secs[-1]['day'] if secs else 'none'}, not {day}: give "
                             f"--title to start the {day} entry")
        last = own_entry(path, day)
        if last is None:
            raise NotesError(f"{path.name}: the last entry of {day} (« {secs[-1]['title']} ») is on the default "
                             "branch already, another stream's or an earlier PR's: give --title to start your own")
        meta["continues"] = last["id"]
        fid = f"{last['id']}.cont-{meta['at'][11:19].replace(':', '')}-{_secrets.token_hex(2)}"
        text = "\n".join(body) + "\n"
        what = "lines"
    f = frags.folder(path) / f"{fid}.md"
    _create(f, frags.render(meta, text), _newline(path))
    return what, f


def _from_heading(body: str) -> str:
    lines = body.split("\n")
    start = next((i for i, x in enumerate(lines) if _HEADING_RE.match(x)), 0)
    return "\n".join(lines[start:]).rstrip()


def log_sections(path: Path, kind: str = "adr") -> list[dict]:
    """Every dated section of a log in reading order, both forms: the legacy file's (:func:`adr_entries`), then its
    fragments' (research_graph.fragments): {id, day, title, line (of its heading in its file, from 1), text, file}. A
    fragment's id is its file's; a continuation's lines end the text of the entry it continues."""
    out: list[dict] = []
    if path.is_file():
        out = [{**e, "file": path} for e in adr_entries(read(path)[0], kind)]
    index = {s["id"]: s for s in out}
    for f in frags.fragments(path):
        if f.continues:
            parent = index.get(f.continues) or (out[-1] if out else None)
            if parent is not None:
                parent["text"] = parent["text"].rstrip() + "\n" + f.body.rstrip()
            continue
        h = f.heading
        if not h:
            continue
        s = {"id": f.id, "day": h[0], "title": h[1], "line": f.heading_line, "text": _from_heading(f.body),
             "file": f.path}
        out.append(s)
        index[f.id] = s
    return out


def log_text(path: Path) -> str:
    """The whole log as one text (LF line ends): the legacy file as it is (empty when there is none), the
    continuations of its entries at their ends, then each fragment's entry (from its heading) and its continuations,
    in reading order. The legacy text itself when the log has no fragment."""
    return compose(read(path)[0] if path.is_file() else "", frags.fragments(path))


def compose(legacy: str, fr: list[frags.Fragment]) -> str:
    """:func:`log_text` of a legacy text and fragments in reading order (research_graph.fragments.order): a head's
    files read through git compose as the checkout's do."""
    if not fr:
        return legacy
    lines = legacy.split("\n")
    by_kind: dict[str, dict[str, dict]] = {}
    inserts: dict[int, list[str]] = {}
    tail = ""
    for f in fr:
        if f.continues:
            k = f.kind or "journal"
            if k not in by_kind:
                by_kind[k] = {e["id"]: e for e in adr_entries(legacy, k)}
            e = by_kind[k].get(f.continues)
            if e is not None:
                inserts.setdefault(e["line"] - 1 + len(e["text"].split("\n")), []).append(f.body.rstrip())
            else:
                tail += "\n" + f.body.rstrip()
        elif f.heading:
            tail += "\n\n" + _from_heading(f.body)
    for at in sorted(inserts, reverse=True):
        lines[at:at] = "\n".join(inserts[at]).split("\n")
    head = "\n".join(lines).rstrip()
    return (head + tail).lstrip("\n") + "\n"


def last_day_of(path: Path) -> str | None:
    """The date of a log's last dated entry, both forms (:func:`last_day` of :func:`log_text`)."""
    return last_day(log_text(path)) if path.is_file() or fragmented(path) else None


def fragment_problems(path: Path, kind: str) -> list[str]:
    """What is wrong with a log's fragments (research_graph.fragments.problems), and a continuation of an entry the
    log does not hold, each line led by the log's fragments folder."""
    if not fragmented(path):
        return []
    out = frags.problems(path, kind)
    legacy_ids = {e["id"] for e in adr_entries(read(path)[0], kind)} if path.is_file() else set()
    ids = legacy_ids | {f.id for f in frags.fragments(path)}
    out += [f"{f.path.name}: continues {f.continues!r}, an entry the log does not hold"
            for f in frags.fragments(path) if f.continues and f.continues not in ids]
    # a reader of the whole text (a head's, a digest) gives each heading research_graph sync's id: a fragment's must
    # be the same, or the two readers name the entry apart
    computed = adr_entries(log_text(path), kind)
    out += [f"{Path(s['file']).name}: its id is {s['id']}, the log's text gives it {c['id']}: rename the file"
            for s, c in zip(log_sections(path, kind), computed) if s["file"] != path and s["id"] != c["id"]]
    d = frags.folder(path).name
    return [f"{d}/{x}" for x in dict.fromkeys(out)]


# --- ADR log ---

def headings(text: str) -> list[tuple[str, str]]:
    """(date, title) of every dated ``##`` heading, as research_graph sync reads them."""
    return [(m.group(1), m.group(2)) for m in map(_HEADING_RE.match, text.splitlines()) if m]


def adr_id(day: str, title: str, existing: list[tuple[str, str]], kind: str = "adr") -> str:
    """The node id research_graph sync gives a heading: ``adr-<date>-<slug>``, ``-1``, ``-2``... on a repeat."""
    base = f"{kind}-{day}-{actions.slug(title) if title else 'entry'}"
    n = sum(1 for d, t in existing if f"{kind}-{d}-{actions.slug(t) if t else 'entry'}" == base)
    return f"{base}-{n}" if n else base


def find_adr(text: str, ref: str, kind: str = "adr") -> tuple[str, str, str]:
    """(date, title, id) of the ADR named by its id or its exact title (the last one when titles repeat)."""
    found: list[tuple[str, str, str]] = []
    seen: list[tuple[str, str]] = []
    for day, title in headings(text):
        nid = adr_id(day, title, seen, kind)
        seen.append((day, title))
        if ref in (nid, title, ADR_SUFFIX_RE.sub("", title)):
            found.append((day, title, nid))
    if not found:
        raise NotesError(f"{ref}: no ADR with this id or title")
    return found[-1]


def find_in_log(path: Path, ref: str, kind: str = "adr") -> tuple[str, str, str]:
    """:func:`find_adr` over a log's both forms (:func:`log_sections`): a fragment is named by its own id."""
    found = [(s["day"], s["title"], s["id"]) for s in log_sections(path, kind)
             if ref in (s["id"], s["title"], ADR_SUFFIX_RE.sub("", s["title"]))]
    if not found:
        raise NotesError(f"{ref}: no ADR with this id or title")
    return found[-1]


def next_adr_id(path: Path, day: str, title: str, kind: str = "adr") -> str:
    """The id the next ADR ``day — title`` of the log gets: research_graph sync's (:func:`adr_id`) for a legacy log;
    unique among both forms' ids for a log with fragments (its fragment's file name)."""
    if fragmented(path):
        base = f"{kind}-{day}-{actions.slug(title) if title else 'entry'}"
        return _unique(base, {s["id"] for s in log_sections(path, kind)})
    return adr_id(day, title, headings(read(path)[0] if path.is_file() else ""), kind)


FIELDS = [("context", "Context"), ("decision", "Decision"), ("scope", "Scope"), ("why", "Why"),
          ("target", "Target compatibility"), ("revisit", "Revisit if"), ("why_not_script", "Why not a script")]
OPTIONAL = ("scope", "target", "why_not_script")   # written when given: a one-way door's two fields, a rule's why
REVERSAL_FIELDS = [("supersedes", "Supersedes"), ("trigger", "Trigger"), ("context", "Context"),
                   ("decision", "New decision"), ("why", "Why"), ("migration", "Migration"),
                   ("revisit", "Revisit if")]
TODO = "TODO"


def _label(old: str, label: str) -> str:
    """French "Décision" when the log mostly writes it so."""
    if label == "Decision" and old.count("**Décision.**") > old.count("**Decision.**"):
        return "Décision"
    return label


def _field(label: str, value: str, width: int) -> list[str]:
    """``**Label.** text``: the value's first paragraph on the label's line, then its lists and paragraphs."""
    blocks = _group(value.strip())
    out = [f"**{label}.**"]
    if blocks and blocks[0][0] == "":
        out = _fill(f"**{label}.** {blocks[0][1]}", "", width)
        blocks = blocks[1:]
    for lead, body in blocks:
        out += [body] if lead is None else ([""] if lead == "" else []) + _fill(body, lead, width)
    return out


def _parts(old: str, spec: list, fields: dict, width: int) -> tuple[list[str], list[str]]:
    """(the fields left TODO, each field's text) of an ADR: a required one missing is written TODO; an optional one
    (:data:`OPTIONAL`) only when given, and reported when given as TODO."""
    todo = [k for k, _ in spec if k not in fields and k not in OPTIONAL]
    todo += [k for k in OPTIONAL if fields.get(k) == TODO]
    parts = ["\n".join(_field(_label(old, label), fields.get(key, TODO), width)) for key, label in spec
             if key not in OPTIONAL or key in fields]
    return todo, parts


def _reversal(path: Path, reverses: str, title: str, fields: dict, kind: str) -> tuple[str, str]:
    """(the title, the id superseded) of a reversal, its Supersedes field set in ``fields``: an ADR of the log (its
    title the default), or an answered DDR (a decision pin's, brain.pins: a title is needed)."""
    if DDR_ID_RE.match(reverses):
        if not title.strip():
            raise NotesError(f"adr new --reverses {reverses}: a DDR has no ADR title to reverse: give the title")
        fields.setdefault("supersedes", f"the answer of the DDR (`{reverses}`)")
        return title, reverses
    o_day, o_title, supersedes = find_in_log(path, reverses, kind)
    fields.setdefault("supersedes", f"{o_day} — {o_title} (`{supersedes}`)")
    return title or f"REVERSAL: {ADR_SUFFIX_RE.sub('', o_title)}", supersedes


def adr_new(path: Path, title: str, fields: dict, day: str | None = None, reverses: str = "",
            kind: str = "adr", width: int = WIDTH) -> dict:
    """Append a dated ADR to a decision log: ``## <day> — <title>`` and its fields (a missing one is written TODO).
    ``reverses`` (an ADR id or title) makes it ``REVERSAL: <original title>`` with its Supersedes, Trigger, New
    decision and Migration fields. Returns {"id", "title", "supersedes", "todo", "file"}. A log with fragments
    (:func:`fragmented`) gets the ADR as a new fragment, ``<folder>/<id>.md``; its legacy file is not touched."""
    day = day or date.today().isoformat()
    split = fragmented(path)
    if not split and not path.is_file():
        raise NotesError(f"{path}: no decision log here")
    old, nl = (log_text(path), _newline(path)) if split else read(path)
    supersedes = ""
    spec = FIELDS
    fields = {k: v for k, v in fields.items() if v}
    if reverses:
        title, supersedes = _reversal(path, reverses, title, fields, kind)
        spec = REVERSAL_FIELDS + [f for f in FIELDS if f[0] in OPTIONAL and fields.get(f[0])]
    if not title.strip():
        raise NotesError("adr new: a title is needed")
    title = " ".join(title.split())
    nid = next_adr_id(path, day, title, kind)
    todo, parts = _parts(old, spec, fields, width)
    entry = f"## {day} — {title}\n\n" + "\n\n".join(parts) + "\n"
    if split:
        written = frags.folder(path) / f"{nid}.md"
        _create(written, frags.render({"format": str(frags.FORMAT), "kind": kind, "at": _now()}, entry), nl)
    else:
        _append(path, old, old.rstrip() + "\n\n" + entry, nl)
        written = path
    return {"id": nid, "title": title, "supersedes": supersedes, "todo": todo, "file": written}


# --- reading (brain journal last, brain adr show) ---

_SECTION_END = re.compile(r"^#{1,2}\s")


def dated_sections(text: str) -> list[dict]:
    """The dated ``## YYYY-MM-DD — title`` sections of a journal or a decision log, in order (the headings
    :func:`headings` reads): {day, title, line (its heading's, from 1), text (the heading down to the next heading of
    level 1 or 2, its trailing blank lines dropped)}."""
    lines = text.split("\n")
    starts = [(i, m) for i, m in enumerate(map(_HEADING_RE.match, lines)) if m]
    out = []
    for i, m in starts:
        end = next((j for j in range(i + 1, len(lines)) if _SECTION_END.match(lines[j])), len(lines))
        out.append({"day": m.group(1), "title": m.group(2), "line": i + 1, "text": "\n".join(lines[i:end]).rstrip()})
    return out


def adr_entries(text: str, kind: str = "adr") -> list[dict]:
    """Each ADR (or SDR) of a decision log: :func:`dated_sections` with the node id research_graph sync gives it."""
    seen: list[tuple[str, str]] = []
    out = []
    for s in dated_sections(text):
        out.append({"id": adr_id(s["day"], s["title"], seen, kind), **s})
        seen.append((s["day"], s["title"]))
    return out
