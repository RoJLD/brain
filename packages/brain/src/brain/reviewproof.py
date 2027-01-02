"""The signed review: what a merge gate on another machine reads under config.json ``merge.review_proof: "signed"``
(wi-brain-review-stamp-proof). Standard library and git only.

**The line, ``brain.review/v1``.** One JSON object per line of ``streams/review/stamp.jsonl`` on the machine's branch of
the seat stream (brain.stream): ``v`` (1), ``kind`` (``review``), ``at`` (UTC, to the millisecond), ``machine``, ``repo``
(``owner/name``), ``head`` (the full sha reviewed), ``pr``, the counts ``findings``, ``fixed``, ``contested`` and
``filed`` (the open lows filed as items, which hold no merge: brain.review.standing),
``note`` (the sha256 of the review's note as the stamp keeps it, never its text) and ``sig``, the signature of brain.msg over the rest under a
namespace of its own (:data:`NAMESPACE`), so that no signed message is ever a review.

**Written** by ``brain review stamp --pr N --note FILE`` alone, after the local stamp (:func:`send`). Under ``signed``,
the command refuses ``--pr`` without a note: the line names what was written of the review.

**Read** by the gate when it holds no stamp of its own for the head (:class:`Proofs`). The stream is fetched first: one
that cannot be read blocks, as an unread commit status does, and so does a machine's branch that no longer holds every
line this machine has read of it (:func:`_kept`). Only the lines of this repo and this exact head are judged:

- signed by the key config.json declares for its branch's machine, of version 1, well formed, dated :data:`AHEAD` ahead
  of this clock at most: it counts;
- signed so, but dated further ahead, malformed, or of a later version: it may leave findings open, so it blocks;
- not signed so: it is said, and decides nothing but this: no review is carried past it from a first parent.

Of one machine, a line gives way to a later one only when that one counts, stands after it in the file and is dated
after it (:func:`_standing`): the order of the file alone is not the order of writing (two stores of one machine merge
theirs, brain.stream.push), nor is the date (a clock set back). Of those that stand, the one that leaves the most open
decides. A line written twice is its first copy.

Between machines the newest line decides; those within :data:`AHEAD` of it are as new, two clocks being what they are,
and the one that leaves the most open decides. The commit status ``brain/review`` is still posted, for a person to read:
under ``signed`` the gate does not read it.

**What it proves**: which machine recorded the review, on which head, with which counts and which note. Not that the note
is true: that stays the word of the session that wrote it.

``login``, the default, changes nothing: the gate reads the commit status (brain.review.status_review), no line is
written and no key is used. Any other value is read as ``signed``, never as the weaker one, and so is a config.json that
cannot be read. When ``$BRAIN_CONFIG`` names another file than the brain's own, and the brain's own says ``signed``, its
word, its keys, its stream and its ``merge.repos.<owner/name>.review_exempt`` hold (:func:`governing`).
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

from . import config, machine, msg, stream
from .review import ReviewError, standing

V = 1
KIND = "review"                      # the stream's kind: streams/review/
WRITER = "stamp"                     # the one writer of a machine: brain review stamp
NAMESPACE = "brain-review"           # the signature's own: a message's never verifies as a review's
MODES = ("login", "signed")          # merge.review_proof; the first is the default
COUNTS = ("findings", "fixed", "contested", "filed")   # filed: the open lows filed as items (brain.review.standing)
FIELDS = ("v", "kind", "at", "machine", "repo", "head", "pr", *COUNTS, "note", "sig")
AHEAD = timedelta(minutes=5)         # what two machines' clocks may differ by
SEEN = "refs/brain-review-seen"      # each machine's tip as a gate here last read it, whatever a fetch does since
TIMEOUT = 60


def _says(cfg: config.Config) -> str:
    """What one config.json says of ``merge.review_proof``."""
    if cfg.error:
        return "signed"
    merge = cfg.data.get("merge", {}) if isinstance(cfg.data, dict) else None
    given = merge.get("review_proof", MODES[0]) if isinstance(merge, dict) else None
    return MODES[0] if given == MODES[0] else "signed"


def governing(cfg: config.Config) -> config.Config:
    """The configuration whose word and keys hold: the brain's own when ``$BRAIN_CONFIG`` names another file and the
    brain's own says ``signed``, else ``cfg``."""
    own = config.anchored(cfg)
    return own if own is not None and _says(own) == "signed" else cfg


def mode(cfg: config.Config | None) -> str:
    """``merge.review_proof``: ``login`` when it is not set; a value this engine does not know is ``signed``, and so is
    a config.json that cannot be read."""
    return MODES[0] if cfg is None else _says(governing(cfg))


def signed(cfg: config.Config | None) -> bool:
    return mode(cfg) == "signed"


def _unreadable(cfg: config.Config) -> str:
    return f"config.json cannot be read, so merge.review_proof is taken as signed: {cfg.error}" if cfg.error else ""


def note_digest(note: str) -> str:
    return hashlib.sha256(note.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _when(text) -> datetime | None:
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _count(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool) and x >= 0


def well_formed(rec: dict) -> bool:
    """Whether a line says all a review must (a key it does not know is ignored); its signature is judged apart."""
    return (rec.get("v") == V and not isinstance(rec["v"], bool) and rec.get("kind") == KIND
            and _when(rec.get("at")) is not None
            and all(isinstance(rec.get(k), str) and rec[k] for k in ("machine", "repo", "pr"))
            and bool(re.fullmatch(r"[0-9a-f]{40}", str(rec.get("head"))))
            and bool(re.fullmatch(r"[0-9a-f]{64}", str(rec.get("note"))))
            and all(_count(rec.get(k)) for k in COUNTS)
            and _open(rec) >= 0)


def _verified(rec: dict, machine_name: str, keys: dict) -> tuple[bool, str]:
    try:
        state, why = msg.verify(rec, machine_name, keys, namespace=NAMESPACE)
    except Exception as exc:   # noqa: BLE001 - a broken line counts for nothing, and never stops the others' reading
        return False, f"its signature cannot be read ({type(exc).__name__})"
    return state == "verified", why


def _store(cfg: config.Config) -> stream.Store:
    st = stream.open_store(cfg.file.parent if cfg.file is not None else None, cfg.data)
    if not st.sync:
        raise stream.StreamError("the stream does not sync: no remote, or coordination.stream.sync is not on")
    return st


def _open(rec: dict) -> int:
    """The findings left open that hold the merge: a low filed as an item does not."""
    return rec["findings"] - rec["fixed"] - rec["contested"] - rec["filed"]


def send(cfg: config.Config, slug: str, head: str, stamp: dict, now: datetime | None = None) -> str:
    """The review ``stamp`` (brain.review.stamp's record) signed by this machine, appended to its stream and pushed;
    the machine's name. :class:`brain.review.ReviewError` when it cannot be written, or was not sent."""
    cfg = governing(cfg)
    if cfg.error:
        raise ReviewError(_unreadable(cfg))
    me, keys = machine.name(), msg.declared_keys(cfg.data)[0]
    note = str(stamp.get("note") or "")
    if not note.strip():
        raise ReviewError("a signed review names its note: --note FILE")
    if me not in keys:
        raise ReviewError(f"config.json declares no key for {me} (coordination.stream.keys): brain msg key init, then "
                          "brain msg key add")
    at = (now or _now()).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    rec = {"v": V, "kind": KIND, "at": at, "machine": me, "repo": slug, "head": head, "pr": str(stamp.get("pr") or ""),
           **{k: int(stamp.get(k) or 0) for k in COUNTS}, "filed": standing(stamp)[1], "note": note_digest(note)}
    try:
        st = _store(cfg)
        rec["sig"] = msg.sign(rec, me, NAMESPACE)
        if not (well_formed(rec) and _verified(rec, me, keys)[0]):
            raise ReviewError(f"the signing key config.json declares for {me} is not this machine's (brain msg key)")
        stream.append(st, KIND, WRITER, rec, f"review: {slug}@{head[:12]}")
        sync = stream.push(st, timeout=TIMEOUT)
    except (stream.StreamError, msg.MsgError, OSError) as exc:
        raise ReviewError(str(exc)) from None
    if not sync.pushed:
        raise ReviewError(f"{sync.error or sync.skipped}; the next push carries it: brain msg push")
    return me


def _raw(st: stream.Store, ref: str) -> list[str]:
    """The lines of the reviews at the tip of ``ref``, as written; [] when it holds none."""
    out: list[str] = []
    for path, blob in stream.blobs(st, ref, f"{stream.TOP}/{KIND}/"):
        if blob is None:
            raise stream.StreamError(f"{path} at {ref}")
        out += filter(str.strip, blob.decode("utf-8", "replace").split("\n"))
    return out


def _kept(st: stream.Store, keys: dict) -> str:
    """Why a machine's branch cannot be trusted to hold every line this machine has read, '' when it does: a branch
    only grows, and keeps every line (brain.stream never forces a push, and merges by union), so one that went back, or
    whose newer commit lacks a line, may miss a review. The tips read are noted."""
    for m in sorted(set(keys) - {st.machine}):
        mirror, seen = st.mirror(m), f"{SEEN}/{m}"
        now, before = stream.tip(st, mirror), stream.tip(st, seen)
        if before and before != now:
            grown = now and stream.git(st.repo, "merge-base", "--is-ancestor", before, now).returncode == 0
            if not grown or set(_raw(st, seen)) - set(_raw(st, mirror)):
                return (f"the stream's branch of {m} no longer holds what was read of it here ({before[:12]}): brain "
                        f"msg push on {m} puts it back")
        if now and now != before:
            stream.git(st.repo, "update-ref", seen, now)
    return ""


def _lines(st: stream.Store) -> list[tuple[str, dict | str]]:
    """Every line of the reviews, (the branch's machine, the line; its text when it is not a JSON object), in the order
    each machine wrote them; those of a later version too, which brain.stream.records leaves out."""
    out: list[tuple[str, dict | str]] = []
    for m in stream.machines(st):
        for raw in _raw(st, st.branch if m == st.machine and stream.tip(st) else st.mirror(m)):
            try:
                rec = json.loads(raw)
            except (ValueError, RecursionError):
                rec = raw
            out.append((m, rec if isinstance(rec, dict) else raw))
    return out


def _standing(lines: list[tuple[str, str, dict]]) -> list[tuple[str, str, dict]]:
    """Of one machine's lines (state, why, line) in the file's order, those no later one replaces: a line that counts,
    after it in the file and dated after it. A line whose date cannot be read is replaced by none."""
    out = []
    for i, (state, why, rec) in enumerate(lines):
        at = _when(rec.get("at"))
        if at is None or not any(s == "counts" and _when(r["at"]) > at for s, _, r in lines[i + 1:]):
            out.append((state, why, rec))
    return out


class Proofs:
    """The signed reviews one gate reads: the stream fetched once, at the first head asked for."""

    def __init__(self, cfg: config.Config, slug: str, now: datetime | None = None):
        self.cfg, self.slug, self.now = governing(cfg), slug, now or _now()
        self.keys = msg.declared_keys(self.cfg.data)[0]
        self._all: list[tuple[str, dict | str]] | None = None
        self._unread = ""

    def _read(self) -> None:
        if self._all is not None:
            return
        self._all = []
        try:
            if self.cfg.error:
                raise stream.StreamError(_unreadable(self.cfg))
            st = _store(self.cfg)
            got = stream.fetch(st, timeout=TIMEOUT)
            if not got.fetched:
                raise stream.StreamError(got.error or got.skipped)
            if why := _kept(st, self.keys):
                raise stream.StreamError(why)
            self._all = _lines(st)
        except (stream.StreamError, OSError) as exc:
            self._unread = f"the signed reviews could not be read ({exc})"

    def _names(self, rec: dict | str, head: str) -> bool:
        if isinstance(rec, str):
            return head in rec
        return rec.get("head") == head and str(rec.get("repo")).lower() == self.slug.lower()

    def _judge(self, rec: dict | str, m: str) -> tuple[str, str]:
        """(``counts``, ``doubt`` or ``nothing``, why) of a line that names this head."""
        if isinstance(rec, str):
            return "nothing", "it is not a JSON object"
        v = rec.get("v")
        if m in self.keys and isinstance(v, int) and v > V:   # how a later version signs is not known here
            return "doubt", f"it is of version {v}, which this engine does not read"
        if rec.get("machine") != m:
            return "nothing", "it names another machine than its branch's"
        ok, why = _verified(rec, m, self.keys)
        if not ok:
            return "nothing", why or "its signature does not verify"
        if not well_formed(rec):
            return "doubt", "it is malformed"
        if _when(rec["at"]) > self.now + AHEAD:
            return "doubt", f"it is dated {rec['at']}, ahead of this machine's clock"
        return "counts", ""

    def of(self, head: str) -> tuple[dict | None, str, bool]:
        """(the review signed for ``head`` as a stamp, how it is held, False); or (None, why not, whether nothing may be
        carried past it: the stream unread, or a line that names this head and does not count). Never raises for what a
        line holds."""
        self._read()
        if self._unread:
            return None, self._unread, True
        signed_by: dict[str, dict[bytes, tuple[str, str, dict]]] = {}   # of each machine, by what its signature covers
        ignored: list[str] = []
        for m, rec in self._all or []:
            if not self._names(rec, head):
                continue
            state, why = self._judge(rec, m)
            if state == "nothing":
                ignored.append(f"{m}'s line counts for nothing: {why}")
            else:
                signed_by.setdefault(m, {}).setdefault(msg.payload(rec), (state, why, rec))   # a copy is the first
        said = "".join(f"; {x}" for x in dict.fromkeys(ignored[-2:]))
        standing = {m: _standing(list(lines.values())) for m, lines in signed_by.items()}
        doubts = [f"{m}'s line may leave findings open: {why} (stamp again on {m}, dated after it, or push a new head)"
                  for m, lines in standing.items() for state, why, _ in lines if state == "doubt"]
        if doubts:
            return None, "; ".join(doubts[-2:]) + said, True
        if not standing:
            return None, ("no signed review names this head (merge.review_proof: signed; brain review stamp HEAD "
                          f"--note FILE --pr N, on the machine that reviewed it){said}"), bool(ignored)
        m, rec = self._decides({m: [rec for _, _, rec in lines] for m, lines in standing.items()})
        return ({"head": head, **{k: rec[k] for k in COUNTS}, "open": _open(rec), "by": m, "pr": rec["pr"],
                 "note_sha256": rec["note"]}, f"signed by {m}, note {rec['note'][:12]}{said}", False)

    @staticmethod
    def _decides(standing: dict[str, list[dict]]) -> tuple[str, dict]:
        """(the machine, the line) that decides: of each machine, the line that leaves the most open, as new as its
        newest; then the newest machine, and among those as new as two clocks can tell, the most left open."""
        each = {m: (max(_when(r["at"]) for r in lines), max(lines, key=_open)) for m, lines in standing.items()}
        newest = max(at for at, _ in each.values())
        near = [(_open(r), at, m) for m, (at, r) in each.items() if at >= newest - AHEAD]
        m = max(near)[2]
        return m, each[m][1]


def refusal(cfg: config.Config | None, pr: str, note: str, github: bool) -> str:
    """Why ``brain review stamp`` may not record this review, '' when it may: under ``signed``, a pull request's review
    comes with its note. Said before anything is written."""
    if signed(cfg) and pr and github and not note.strip():
        return _unreadable(governing(cfg)) or (
            "config.json merge.review_proof is signed: a pull request's review is recorded with its note (--note FILE), "
            "which the signed line names by its digest")
    return ""


__all__ = ["FIELDS", "KIND", "MODES", "NAMESPACE", "Proofs", "V", "governing", "mode", "note_digest", "refusal", "send",
           "signed"]
