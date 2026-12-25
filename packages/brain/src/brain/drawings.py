"""A validated drawing is what the screen is judged against (check ``screen.drawing``): what a repo's screen sheets
say of their drawings, and the item that closes with a mockup nobody compared, at zero token.

A screen can be written again beside its drawing, lose half of it, and pass every test: a test compares the app with
itself. A repo that describes its screens as files (``screens/<screen>.screen.json``, a trial format, ``v`` 0) may
say in each sheet's ``drawing`` which picture the owner validated and what the screen has not taken from it yet:

- ``source`` (a link), ``approved`` ``{by, on}``;
- ``views`` ``{size: {image, sha256}}``: the drawing's pictures, files of the repo;
- ``gaps`` ``[{id, what}]``: what the screen still misses; absent, nobody looked; empty, nothing is missing;
- ``compared`` ``{on, by, verdict, commit, views: {size: {drawing, image, sha256}}}``: the screen's pictures beside the
  drawing's, ``drawing`` being the hash of the picture compared: a drawing that changed since voids it. ``verdict``
  is ``proposed`` (a session compared) or ``accepted`` (the person named in ``by`` saw both and said yes);
- ``compared.drawn`` ``{path: sha256}``, when given: the files that draw the screen, as they were when it was
  compared (hashed with LF line ends, the same on every machine): one that changed since voids the comparison too;
- or ``{none: why}``, for a screen that has no drawing.

:func:`problems` says what is missing for a sheet's own ``status`` to be believed. It reads what is declared and the
files' hashes; it never judges two pictures, and cannot tell who wrote ``accepted``: a person's look stays a person's.

It is a signal: an ``info`` finding of brain audit, a line without a refusal in the scout and at an item's close
(:func:`close_note`). A check that refuses comes once the signal has proved right on real screens.
"""

from __future__ import annotations

import hashlib
import json
import re

FOLDER = "screens/"
SUFFIX = ".screen.json"
VERSION = 0
NOT_BUILT = ("written", "missing")   # a sheet's status: the screen is not in service, nothing to compare yet
VERDICTS = ("proposed", "accepted")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
OID = re.compile(rb"^oid sha256:([0-9a-f]{64})\r?$", re.M)   # a Git LFS pointer's: the sha256 of the file it stands for
SHEET_MAX = 1024 * 1024       # characters of a sheet that are parsed (a real one: a few thousand)
FILE_MAX = 32 * 1024 * 1024   # bytes of a picture, or of a file that draws the screen, that are read
OVER = f"over {FILE_MAX // 1024 ** 2} MiB, not read"


class TooBig(ValueError):
    """A file over :data:`FILE_MAX`: a ``read`` raises it instead of reading the file."""


def sheets(files) -> list[str]:
    """The paths of the screen sheets among ``files``: right under screens/, at the repo's root."""
    return sorted(p for p in files if p.startswith(FOLDER) and p.endswith(SUFFIX) and "/" not in p[len(FOLDER):])


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _sha(data: bytes) -> str:
    """The sha256 of a file of the repo. One kept in Git LFS is a small pointer in the commit (and in a checkout made
    without its content): the hash that pointer names, '' when it names none."""
    from . import public   # here: brain close imports this module and never reads a picture
    if len(data) < public.LFS_READ and public.lfs_pointer(data):
        oid = OID.search(data)
        return oid.group(1).decode("ascii") if oid else ""
    return hashlib.sha256(data).hexdigest()


def _picture(where: str, view, read) -> str:
    """What is wrong with a declared picture ``{image, sha256}`` ('' when the file is there and is the one hashed)."""
    view = _dict(view)
    image, sha = view.get("image"), view.get("sha256")
    if not isinstance(image, str) or not image or not isinstance(sha, str) or not SHA256.match(sha):
        return f"{where} needs an image (a file of the repo) and its sha256"
    try:
        data = read(image)
    except TooBig:
        return f"{where}: {image} is {OVER}"
    if data is None:
        return f"{where}: {image} is not in the repo"
    return "" if _sha(data) == sha else f"{where}: {image} is not the picture its sha256 names"


def _compared(drawing: dict, views: dict, read) -> list[str]:
    """What keeps a sheet's comparison from standing for its screen; [] when it is accepted and still holds."""
    done = drawing.get("compared")
    if not isinstance(done, dict):
        return ["the screen was never put beside its drawing (drawing.compared)"]
    out, mine = [], _dict(done.get("views"))
    for size, view in sorted(views.items()):
        if size not in mine:
            out.append(f"{size}: not compared")
        elif _dict(mine[size]).get("drawing") != _dict(view).get("sha256"):
            out.append(f"{size}: the drawing changed since it was compared")
        elif bad := _picture(f"compared {size}", mine[size], read):
            out.append(bad)
    out += _moved(done, read)
    if done.get("verdict") not in VERDICTS:
        out.append(f"drawing.compared.verdict is one of {', '.join(VERDICTS)}")
    elif done["verdict"] != "accepted":
        out.append("compared by a session, not accepted by a person yet")
    elif not done.get("by"):
        out.append("accepted by nobody named (drawing.compared.by)")
    return out


def _moved(done: dict, read) -> list[str]:
    """The files that draw the screen changed since it was compared (``compared.drawn``); another shape than a map of
    paths to hashes is left to the repo's own check."""
    drawn = done.get("drawn")
    if not isinstance(drawn, dict):
        return []
    late, big = [], []
    for path, sha in sorted(drawn.items()):
        try:
            data = read(path)
        except TooBig:
            big.append(path)
            continue
        if data is None or _sha(data.replace(b"\r\n", b"\n")) != sha:
            late.append(path)
    return [f"{what}: {', '.join(some[:3])}" + (f" and {len(some) - 3} more" if len(some) > 3 else "")
            for what, some in (("what draws the screen changed since it was compared", late),
                               (f"what draws the screen is {OVER}", big)) if some]


def _gaps(drawing: dict) -> list[str]:
    gaps = drawing.get("gaps")
    if gaps is None:
        return ["what it has not taken from the drawing is not listed (drawing.gaps, [] when nothing)"]
    if not isinstance(gaps, list) or not all(isinstance(g, dict) and g.get("what") for g in gaps):
        return ["drawing.gaps is a list of {id, what}"]
    return []


def problems(doc, read) -> list[str]:
    """What a sheet lacks for its screen to be believed faithful to its drawing. ``read(path)`` gives the bytes of a
    file of the repo, None when it holds none, and raises :class:`TooBig` for one it did not read. A sheet of another
    version is not judged. A screen not built yet is asked for its drawing's pictures alone; one being redone
    (``redo``) for its gaps too; any other for an accepted comparison as well."""
    if not isinstance(doc, dict) or doc.get("v") != VERSION or isinstance(doc.get("v"), bool):
        return []
    drawing, status = doc.get("drawing"), doc.get("status")
    if drawing is None:
        return [] if status in NOT_BUILT else ["it does not say which drawing it follows (drawing, or {none: why})"]
    if not isinstance(drawing, dict):
        return ["drawing is not an object"]
    if "none" in drawing:
        why = drawing["none"]
        return [] if isinstance(why, str) and why.strip() else ["drawing.none says why the screen has no drawing"]
    views = _dict(drawing.get("views"))
    out = [bad for size, view in sorted(views.items()) if (bad := _picture(f"drawing {size}", view, read))]
    if not views:
        out.append("its drawing has no picture in the repo (drawing.views)")
    if status in NOT_BUILT:
        return out
    return out + _gaps(drawing) + ([] if status == "redo" else _compared(drawing, views, read))


def of_text(text: str | None, read) -> list[str]:
    """:func:`problems` of a sheet as written."""
    if len(text or "") > SHEET_MAX:
        return [f"it is over {SHEET_MAX} characters, not read"]
    try:
        doc = json.loads(text or "")
    except ValueError:
        return ["it is not JSON"]
    except RecursionError:
        return ["it is nested too deep to be read"]
    return problems(doc, read)


def close_note(node: dict | None) -> str:
    """The line for an item that names a mockup (``props.mockup``) and says neither how what was delivered compares
    with it (``props.mockup_compared``) nor what it still misses (``props.mockup_gaps``); '' otherwise. Never a
    refusal."""
    node = node or {}
    props = _dict(node.get("props"))
    said = any(str(props.get(k) or "").strip() for k in ("mockup_compared", "mockup_gaps"))
    if not str(props.get("mockup") or "").strip() or said:
        return ""
    return (f"drawing: {node.get('id')} has a mockup, and nothing says what was delivered was put beside it: compare "
            f"them, then brain item set {node.get('id')} mockup_compared=\"<date, who looked, the two pictures>\", or "
            "mockup_gaps=\"<what is not taken from it yet>\" (a signal, nothing is refused)")
