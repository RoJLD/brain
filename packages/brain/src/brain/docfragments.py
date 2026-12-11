"""Doc fragments (wi-brain-engine-hot-files; docs/formats.md, « Doc fragments »): a list in a Markdown document that
every PR appends to (the README's read commands, the formats' table) kept as a folder of one file per entry, and the
document's region assembled from it by ``brain doc-fragments --write``, checked by ``brain doc-fragments``.

A region is two whole lines of the document, outside any code fence::

    <!-- fragments: docs/fragments/readme-reading -->
    ... what --write assembles, never edited by hand ...
    <!-- /fragments -->

Its folder is relative to the document's own. What goes between the two lines: ``_head.md`` when the folder has one
(a table's header, a code fence's opening), then every other ``*.md`` of the folder in the order of its file name
(a name not starting with ``_``), then ``_tail.md``; each file's text without its trailing newlines, one after the
other, or with a blank line between the fragments when the start line ends with the word ``blank``.

Why the order of the names: two PRs that each add an entry add two files, and the regions they assemble insert their
lines where each name sorts; named after their subject (``graph-export.md``), two new entries rarely sort side by side,
so git merges the two documents as it merges the two folders. Two entries that do sort side by side conflict on the
document alone: take either side, then ``brain doc-fragments --write``.

Every file is read one way (:func:`read`): its bytes as UTF-8, a leading byte-order mark taken off, CRLF and a lone CR
read as LF; the check and the writer split lines alike, so neither a BOM nor a stray CR passes the check while it
changes the document. The writer puts the document's own BOM and CRLF back.

The marker's grammar is doc-fragments v1: a word after the folder this engine does not know is refused, never guessed
(a later grammar may add one); so is a region with no end, an end with no start, a folder that is missing, empty, or
outside the repository, a fragment that holds a marker line, and a fragment that is a symbolic link (it could bring a
file from outside the folder into the document).
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

FORMAT = "doc-fragments/v1"
START = re.compile(r"^<!-- fragments: (?P<dir>[^\s]+)(?P<opts>(?: [a-z]+)*) -->$")
END = "<!-- /fragments -->"
OPTIONS = frozenset({"blank"})
FENCE = re.compile(r"^ {0,3}(```|~~~)")
HEAD, TAIL = "_head.md", "_tail.md"
BOM = b"\xef\xbb\xbf"


@dataclass
class Region:
    """One region of a document: its folder, its lines now and the lines its fragments assemble."""
    doc: Path
    line: int                 # the start marker's line, from 1
    folder: Path
    blank: bool
    now: list[str]
    want: list[str] = field(default_factory=list)
    fragments: int = 0

    @property
    def stale(self) -> bool:
        return self.now != self.want


@dataclass(frozen=True)
class Text:
    """A file as every reader here reads it: its text with LF line ends and no BOM, and what the writer puts back."""
    text: str
    bom: bool
    crlf: bool


def read(path: Path) -> Text:
    """A file's bytes as UTF-8, its leading BOM taken off, CRLF and a lone CR read as LF (module docstring)."""
    raw = path.read_bytes()
    bom = raw.startswith(BOM)
    text = raw[len(BOM):].decode("utf-8") if bom else raw.decode("utf-8")
    return Text(text.replace("\r\n", "\n").replace("\r", "\n"), bom, "\r\n" in text)


def _piece(path: Path) -> str:
    return read(path).text.rstrip("\n")


def _fragment_errors(folder: Path, names: list[str], pieces: list[str]) -> list[str]:
    errors = [f"{folder / n}: a symbolic link, refused (a fragment is a file of its folder)"
              for n in [*names, HEAD, TAIL] if (folder / n).is_symlink()]
    errors += [f"{folder / n}: holds a fragments marker line" for n, text in zip(names, pieces, strict=True)
               if any(START.match(line) or line == END for line in text.split("\n"))]
    if not names:
        errors.append(f"{folder}: no fragment (*.md)")
    return errors


def _fragment_names(folder: Path) -> list[str]:
    """The folder's fragments by name: its ``*.md`` not starting with ``_`` (a link among them, refused later)."""
    return sorted(p.name for p in folder.iterdir()
                  if p.suffix == ".md" and not p.name.startswith("_") and (p.is_file() or p.is_symlink()))


def _own(path: Path) -> str | None:
    """A file's piece when it is a file of its own (no link), else None (a link is never read)."""
    return _piece(path) if path.is_file() and not path.is_symlink() else None


def assemble(folder: Path, blank: bool = False) -> tuple[list[str], int, list[str]]:
    """The lines a folder's fragments make (module docstring), how many fragments, and what is wrong with it."""
    if not folder.is_dir():
        return [], 0, [f"{folder}: no such folder"]
    names = _fragment_names(folder)
    pieces = [_own(folder / n) or "" for n in names]
    errors = _fragment_errors(folder, names, pieces)
    body = ("\n\n" if blank else "\n").join(pieces)
    out = [p for p in (_own(folder / HEAD), body or None, _own(folder / TAIL)) if p is not None]
    return "\n".join(out).split("\n") if out else [], len(names), errors


def _region(doc: Path, top: Path, lines: list[str], i: int, m: re.Match) -> tuple[int, Region | None, list[str]]:
    """The region whose start is line ``i``: the index of its end, the region (None when it cannot be read), errors."""
    try:
        end = lines.index(END, i + 1)
    except ValueError:
        return len(lines), None, [f"{doc}:{i + 1}: fragments {m.group('dir')} has no end ({END})"]
    unknown = [o for o in m.group("opts").split() if o not in OPTIONS]
    nested = [j for j in range(i + 1, end) if START.match(lines[j])]
    folder = (doc.parent / m.group("dir")).resolve()
    if unknown:
        return end, None, [f"{doc}:{i + 1}: {', '.join(unknown)}: not a word of {FORMAT} (known: "
                           f"{', '.join(sorted(OPTIONS))})"]
    if nested:
        return end, None, [f"{doc}:{nested[0] + 1}: a fragments start inside another region"]
    if not folder.is_relative_to(top.resolve()):
        return end, None, [f"{doc}:{i + 1}: {m.group('dir')} is outside the repository"]
    r = Region(doc, i + 1, folder, "blank" in m.group("opts").split(), lines[i + 1:end])
    r.want, r.fragments, errors = assemble(folder, r.blank)
    return end, r, errors


def regions(doc: Path, top: Path) -> tuple[list[Region], list[str]]:
    """A document's regions, each with what its folder assembles, and the errors of its markers."""
    lines = read(doc).text.split("\n")
    found: list[Region] = []
    errors: list[str] = []
    fence = ""
    i = 0
    while i < len(lines):
        line, f = lines[i], FENCE.match(lines[i])
        if fence or f:   # a code fence's lines are an example: its markers too
            fence = "" if (fence and f and f.group(1) == fence) else (fence or f.group(1))
        elif line == END:
            errors.append(f"{doc}:{i + 1}: an end of fragments with no start")
        elif (m := START.match(line)):
            i, r, errs = _region(doc, top, lines, i, m)
            errors += errs
            found += [r] if r else []
        i += 1
    return found, errors


def documents(top: Path) -> list[Path]:
    """The Markdown documents of a repository that hold a region: git's tracked and untracked ``*.md`` files (not
    the ignored ones), else every ``*.md`` under ``top`` for a folder that is no git repository."""
    try:
        out = subprocess.run(["git", "-C", str(top), "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                              "--", "*.md"], capture_output=True, check=True, timeout=60).stdout.decode("utf-8")
        paths = [top / p for p in out.split("\0") if p]
    except (OSError, subprocess.SubprocessError):
        paths = list(top.rglob("*.md"))
    return sorted(p for p in set(paths) if p.is_file() and "<!-- fragments: " in p.read_text(encoding="utf-8",
                                                                                              errors="replace"))


def scan(top: Path, docs: list[Path] | None = None) -> tuple[list[Region], list[str]]:
    """Every region of the repository's documents (or of ``docs``), and the errors met."""
    found: list[Region] = []
    errors: list[str] = []
    for doc in (documents(top) if docs is None else docs):
        r, e = regions(doc, top)
        found += r
        errors += e
    return found, errors


def write(found: list[Region]) -> list[Path]:
    """Rewrite each stale region in place with what its fragments assemble; return the documents changed. The lines
    are split as :func:`regions` split them (:func:`read`), and the document's BOM and CRLF are put back. Run only on
    regions whose scan met no error."""
    by_doc: dict[Path, list[Region]] = {}
    for r in found:
        if r.stale:
            by_doc.setdefault(r.doc, []).append(r)
    for doc, rs in by_doc.items():
        t = read(doc)
        lines = t.text.split("\n")
        for r in sorted(rs, key=lambda r: r.line, reverse=True):
            lines[r.line:r.line + len(r.now)] = r.want   # r.line: the start marker's index + 1, the region's first
        text = "\n".join(lines)
        data = (text.replace("\n", "\r\n") if t.crlf else text).encode("utf-8")
        doc.write_bytes(BOM + data if t.bom else data)
    return sorted(by_doc)
