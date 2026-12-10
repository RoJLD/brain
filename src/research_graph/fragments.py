"""Log fragments: a dated log (a journal, an ADR or SDR log) kept as one file per entry beside its legacy file.

A log ``notes/decisions.md`` has its fragments in the folder of the same name, ``notes/decisions/``; the writers
(``brain journal add``, ``brain adr new``) write a fragment once that folder exists, and every reader reads both forms:
the legacy file first, then the fragments in their order. Two PRs that each add an entry add two files, so neither
conflicts on GitHub (the merge driver's log kind, which GitHub does not run, is no longer needed for them).

A fragment is a Markdown file, ``<id>.md``, that starts with a front matter::

    ---
    format: 1
    kind: adr
    at: 2026-12-10T18:03:11Z
    ---

    ## 2026-12-10 — The title

    **Context.** ...

- ``format``: the fragment format's version (:data:`FORMAT`). A fragment of a newer version is still read (its
  heading and its text), and reported by the check, so an older engine never drops an entry it cannot parse whole.
- ``kind``: ``journal``, ``adr`` or ``sdr``.
- ``at``: when it was written (UTC, ISO 8601): the order of a day's fragments.
- ``continues`` (a journal's lines added to an entry, ``brain journal add`` without ``--title``): the id of the entry
  they continue; the fragment has no heading, and its lines are read at the end of that entry.
- Any other key is kept and reported by the check (:func:`problems`), never dropped.

Its id is its file name less ``.md``: ``<kind>-<date>-<slug>`` (research_graph sync's id for a heading, ``-1``,
``-2``... when the log already holds it), and for a continuation ``<entry id>.cont-<HHMMSS>-<4 hex>``. A file of the
folder without a front matter (a README) is not a fragment.

The order: the legacy file's entries in file order, then the fragments by (date, ``at``, id), a continuation right
after the entry it continues (and its earlier continuations).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

FORMAT = 1
KINDS = ("journal", "adr", "sdr")
KEYS = ("format", "kind", "at", "continues")
_HEADING_RE = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s*[—:\-]*\s*(.*?)\s*$")
_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*?)\s*$")
NAME_RE = re.compile(r"^[a-z]+-\d{4}-\d{2}-\d{2}[A-Za-z0-9_.-]*$")   # a fragment's id: a portable file name


@dataclass
class Fragment:
    """One fragment: its file, its front matter (every key, as text), its body (LF, the front matter and the blank
    lines after it dropped), and the problems its front matter has (an unknown key, a newer format...)."""
    path: Path
    meta: dict[str, str]
    body: str
    problems: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.path.stem

    @property
    def kind(self) -> str:
        return self.meta.get("kind", "")

    @property
    def at(self) -> str:
        return self.meta.get("at", "")

    @property
    def continues(self) -> str:
        return self.meta.get("continues", "")

    @property
    def heading(self) -> tuple[str, str] | None:
        """(date, title) of its ``## YYYY-MM-DD — title`` heading, None for a continuation."""
        for line in self.body.split("\n"):
            m = _HEADING_RE.match(line)
            if m:
                return m.group(1), m.group(2)
        return None

    @property
    def day(self) -> str:
        h = self.heading
        if h:
            return h[0]
        m = _DATE_RE.search(self.continues or self.id)
        return m.group(1) if m else ""

    @property
    def heading_line(self) -> int:
        """The line of its heading in its file (from 1), 1 when it has none."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except OSError:
            return 1
        for i, line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
            if _HEADING_RE.match(line):
                return i
        return 1


def folder(log: str | Path) -> Path:
    """The fragments' folder of a log: ``notes/decisions.md`` -> ``notes/decisions``."""
    return Path(log).with_suffix("")


def enabled(log: str | Path) -> bool:
    """The writers write fragments for ``log`` once its folder exists."""
    return folder(log).is_dir()


def parse(text: str) -> tuple[dict[str, str], str, list[str]] | None:
    """(front matter, body, problems) of a fragment's text; None when the text has no front matter (not a fragment).
    The body keeps its lines (LF) less the blank lines that follow the front matter."""
    text = text.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 3)
    if end < 0:
        if not text.rstrip().endswith("\n---"):
            return None
        end = len(text.rstrip()) - 4
    head, body = text[4:end], text[end + 5:]
    meta: dict[str, str] = {}
    problems: list[str] = []
    for line in head.split("\n"):
        if not line.strip():
            continue
        m = _KEY_RE.match(line)
        if not m:
            problems.append(f"front matter line not read: {line.strip()[:60]!r}")
            continue
        meta[m.group(1)] = m.group(2)
    if "format" not in meta:
        return None
    problems += _meta_problems(meta)
    return meta, body.lstrip("\n").rstrip() + "\n", problems


ADVISORY = ("unknown key ", "newer format ")   # what a reader tolerates: kept and read, reported as a warning


def advisory(problem: str) -> bool:
    """A problem a reader tolerates (an unknown key, a newer format): a warning, not an error."""
    return problem.partition(": ")[2].startswith(ADVISORY) or problem.startswith(ADVISORY)


def _meta_problems(meta: dict[str, str]) -> list[str]:
    out = [f"unknown key {k!r} (kept)" for k in meta if k not in KEYS]
    try:
        version = int(meta.get("format", ""))
    except ValueError:
        return out + [f"format {meta.get('format')!r} is not a whole number"]
    if version > FORMAT:
        out.append(f"newer format {version} than this engine's ({FORMAT}): read as text, upgrade the engine")
    elif version < 1:
        out.append(f"format {version} is not a version")
    if meta.get("kind", "") not in KINDS:
        out.append(f"kind {meta.get('kind', '')!r} is not one of {', '.join(KINDS)}")
    if not meta.get("at"):
        out.append("no 'at' (when it was written)")
    return out


def read(path: Path) -> Fragment | None:
    """The fragment of a file, None when the file has no front matter."""
    try:
        return from_text(path, path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError):
        return None


def from_text(path: Path, text: str) -> Fragment | None:
    """The fragment a file named ``path`` would hold with ``text`` (a file read through git), None without a front
    matter."""
    got = parse(text)
    if got is None:
        return None
    meta, body, problems = got
    return Fragment(Path(path), meta, body, problems)


def fragments(log: str | Path) -> list[Fragment]:
    """The fragments of a log, in reading order (the module's docstring); [] when its folder does not exist."""
    d = folder(log)
    if not d.is_dir():
        return []
    frags = [f for f in (read(p) for p in sorted(d.glob("*.md"))) if f is not None]
    return order(frags)


def order(frags: list[Fragment]) -> list[Fragment]:
    """Entries by (date, at, id), each followed by its continuations by (at, id); a continuation whose entry is not
    a fragment keeps its own place (it continues a legacy entry, read after the legacy file)."""
    def key(f: Fragment) -> tuple[str, str, str]:
        return f.day, f.at, f.id

    heads = sorted((f for f in frags if not f.continues), key=key)
    conts = sorted((f for f in frags if f.continues), key=lambda f: (f.at, f.id))
    ids = {f.id for f in heads}
    out: list[Fragment] = []
    for h in heads:
        out.append(h)
        out += [c for c in conts if c.continues == h.id]
    orphans = sorted((c for c in conts if c.continues not in ids), key=key)
    return orphans + out if orphans else out


def render(meta: dict[str, str], body: str) -> str:
    """A fragment's text: the front matter (``format`` first, then ``kind``, ``at``, ``continues``, then any other key
    in its order) and the body."""
    keys = [k for k in KEYS if k in meta] + [k for k in meta if k not in KEYS]
    head = "\n".join(f"{k}: {meta[k]}" for k in keys)
    return f"---\n{head}\n---\n\n{body.strip()}\n"


def problems(log: str | Path, kind: str | None = None) -> list[str]:
    """What is wrong with a log's fragments, one line each: a front matter's problems, an id that is not a portable
    file name, a kind other than the log's, an entry without its heading or whose heading's date is not its id's, a
    continuation that names no entry of its kind (brain.notes checks that the log holds it)."""
    out: list[str] = []
    frags = fragments(log)
    d = folder(log)
    for p in sorted(d.glob("*.md")) if d.is_dir() else []:
        if p.name != "README.md" and read(p) is None:
            out.append(f"{p.name}: no front matter with a format: not read as a fragment")
    for f in frags:
        where = f"{f.path.name}"
        out += [f"{where}: {x}" for x in f.problems]
        if not NAME_RE.match(f.id) or len(f.id) > 160:
            out.append(f"{where}: the id {f.id!r} is not a portable file name")
        if kind and f.kind and f.kind != kind and f.kind in KINDS:
            out.append(f"{where}: kind {f.kind!r} in a log of {kind!r}")
        if f.continues:
            if f.heading:
                out.append(f"{where}: a continuation has no heading of its own")
            if not f.continues.startswith(f"{f.kind}-"):
                out.append(f"{where}: continues {f.continues!r}, which is not an entry id of its kind")
        else:
            h = f.heading
            if not h:
                out.append(f"{where}: no '## YYYY-MM-DD — title' heading")
            elif f"-{h[0]}" not in f.id:
                out.append(f"{where}: its heading is dated {h[0]}, its id is not")
    return out
