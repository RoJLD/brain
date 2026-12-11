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

The marker's grammar is doc-fragments v1: a word after the folder this engine does not know is refused, never guessed
(a later grammar may add one); so is a region with no end, an end with no start, a folder that is missing, empty, or
outside the repository, and a fragment that holds a marker line.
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


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n").rstrip("\n")


def assemble(folder: Path, blank: bool = False) -> tuple[list[str], int, list[str]]:
    """The lines a folder's fragments make (module docstring), how many fragments, and what is wrong with it."""
    errors: list[str] = []
    if not folder.is_dir():
        return [], 0, [f"{folder}: no such folder"]
    names = sorted(p.name for p in folder.iterdir() if p.is_file() and p.suffix == ".md" and not p.name.startswith("_"))
    if not names:
        errors.append(f"{folder}: no fragment (*.md)")
    pieces = [_text(folder / n) for n in names]
    for n, text in zip(names, pieces, strict=True):
        if any(START.match(line) or line == END for line in text.splitlines()):
            errors.append(f"{folder / n}: holds a fragments marker line")
    body = ("\n\n" if blank else "\n").join(pieces)
    out = [_text(folder / HEAD)] if (folder / HEAD).is_file() else []
    if body:
        out.append(body)
    if (folder / TAIL).is_file():
        out.append(_text(folder / TAIL))
    return "\n".join(out).split("\n") if out else [], len(names), errors


def regions(doc: Path, top: Path) -> tuple[list[Region], list[str]]:
    """A document's regions, each with what its folder assembles, and the errors of its markers."""
    lines = doc.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    found: list[Region] = []
    errors: list[str] = []
    fence = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        f = FENCE.match(line)
        if fence:
            if f and f.group(1) == fence:
                fence = ""
        elif f:
            fence = f.group(1)
        elif line == END:
            errors.append(f"{doc}:{i + 1}: an end of fragments with no start")
        elif (m := START.match(line)):
            opts = m.group("opts").split()
            unknown = [o for o in opts if o not in OPTIONS]
            try:
                end = lines.index(END, i + 1)
            except ValueError:
                errors.append(f"{doc}:{i + 1}: fragments {m.group('dir')} has no end ({END})")
                break
            nested = [j for j in range(i + 1, end) if START.match(lines[j])]
            folder = (doc.parent / m.group("dir")).resolve()
            if unknown:
                errors.append(f"{doc}:{i + 1}: {', '.join(unknown)}: not a word of {FORMAT} (known: "
                              f"{', '.join(sorted(OPTIONS))})")
            elif nested:
                errors.append(f"{doc}:{nested[0] + 1}: a fragments start inside another region")
            elif not folder.is_relative_to(top.resolve()):
                errors.append(f"{doc}:{i + 1}: {m.group('dir')} is outside the repository")
            else:
                r = Region(doc, i + 1, folder, "blank" in opts, lines[i + 1:end])
                r.want, r.fragments, errs = assemble(folder, r.blank)
                errors.extend(errs)
                found.append(r)
            i = end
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
    """Rewrite each stale region in place with what its fragments assemble; return the documents changed. Run only
    on regions whose scan met no error."""
    by_doc: dict[Path, list[Region]] = {}
    for r in found:
        if r.stale:
            by_doc.setdefault(r.doc, []).append(r)
    for doc, rs in by_doc.items():
        raw = doc.read_bytes().decode("utf-8")   # not read_text: its universal newlines would hide a CRLF
        crlf = "\r\n" in raw
        lines = raw.replace("\r\n", "\n").split("\n")
        for r in sorted(rs, key=lambda r: r.line, reverse=True):
            start = r.line   # the start marker's index + 1: the region's first line
            lines[start:start + len(r.now)] = r.want
        text = "\n".join(lines)
        doc.write_text(text.replace("\n", "\r\n") if crlf else text, encoding="utf-8", newline="")
    return sorted(by_doc)
