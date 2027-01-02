"""The signed review: what a merge gate on another machine reads under config.json ``merge.review_proof: "signed"``
(wi-brain-review-stamp-proof). Standard library and git only.

**The line, ``brain.review/v1``.** One JSON object per line of ``streams/review/stamp.jsonl`` on the machine's branch of
the seat stream (brain.stream): ``v`` (1), ``kind`` (``review``), ``at`` (UTC, to the millisecond), ``machine``, ``repo``
(``owner/name``), ``head`` (the full sha reviewed), ``pr``, the counts ``findings``, ``fixed`` and ``contested``,
``note`` (the sha256 of the review's note as the stamp keeps it, never its text) and ``sig``, the signature of brain.msg over the rest under a
namespace of its own (:data:`NAMESPACE`), so that no signed message is ever a review.

**Written** by ``brain review stamp --pr N --note FILE`` alone, after the local stamp (:func:`send`). Under ``signed``,
the command refuses ``--pr`` without a note: the line names what was written of the review.

**Read** by the gate when it holds no stamp of its own for the head (:class:`Proofs`). The stream is fetched first: one
that cannot be read blocks, as an unread commit status does. A line counts when it is well formed, of version 1, signed
by the key config.json declares for its branch's machine, for this repo and this exact head, and dated
:data:`AHEAD` ahead of this clock at most; the newest decides (at the same instant, the one that leaves the most open).
The commit status ``brain/review`` is still posted, for a person to read: under ``signed`` the gate does not read it.

**What it proves**: which machine recorded the review, on which head, with which counts and which note. Not that the note
is true: that stays the word of the session that wrote it.

``login``, the default, changes nothing: the gate reads the commit status (brain.review.status_review), no line is
written and no key is used. Any other value than ``login`` is read as ``signed``, never as the weaker one.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone

from . import config, machine, msg, stream
from .review import ReviewError

V = 1
KIND = "review"                      # the stream's kind: streams/review/
WRITER = "stamp"                     # the one writer of a machine: brain review stamp
NAMESPACE = "brain-review"           # the signature's own: a message's never verifies as a review's
MODES = ("login", "signed")          # merge.review_proof; the first is the default
COUNTS = ("findings", "fixed", "contested")
FIELDS = ("v", "kind", "at", "machine", "repo", "head", "pr", *COUNTS, "note", "sig")
AHEAD = timedelta(minutes=5)         # a line dated further ahead is a wrong clock's: it counts for nothing
TIMEOUT = 60


def mode(cfg: config.Config | None) -> str:
    """``merge.review_proof``: ``login`` when it is not set; a value this engine does not know is ``signed``, and so is
    a config.json that is there and cannot be read."""
    if cfg is not None and cfg.file is not None and cfg.error:
        return "signed"
    merge = cfg.data.get("merge") if cfg is not None and isinstance(cfg.data, dict) else None
    given = merge.get("review_proof", MODES[0]) if isinstance(merge, dict) else MODES[0]
    return MODES[0] if given == MODES[0] else "signed"


def signed(cfg: config.Config | None) -> bool:
    return mode(cfg) == "signed"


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
            and rec["fixed"] + rec["contested"] <= rec["findings"])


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
    return rec["findings"] - rec["fixed"] - rec["contested"]


def send(cfg: config.Config, slug: str, head: str, stamp: dict, now: datetime | None = None) -> str:
    """The review ``stamp`` (brain.review.stamp's record) signed by this machine, appended to its stream and pushed;
    the machine's name. :class:`brain.review.ReviewError` when it cannot be written, or was not sent."""
    me, keys = machine.name(), msg.declared_keys(cfg.data)[0]
    note = str(stamp.get("note") or "")
    if not note.strip():
        raise ReviewError("a signed review names its note: --note FILE")
    if me not in keys:
        raise ReviewError(f"config.json declares no key for {me} (coordination.stream.keys): brain msg key init, then "
                          "brain msg key add")
    at = (now or _now()).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    rec = {"v": V, "kind": KIND, "at": at, "machine": me, "repo": slug, "head": head, "pr": str(stamp.get("pr") or ""),
           **{k: int(stamp.get(k) or 0) for k in COUNTS}, "note": note_digest(note)}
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


class Proofs:
    """The signed reviews one gate reads: the stream fetched once, at the first head asked for."""

    def __init__(self, cfg: config.Config, slug: str, now: datetime | None = None):
        self.cfg, self.slug, self.now = cfg, slug, now or _now()
        self._lines: list[tuple[str, str, dict]] | None = None
        self._unread = ""

    def _read(self) -> None:
        if self._lines is not None:
            return
        self._lines = []
        try:
            st = _store(self.cfg)
            got = stream.fetch(st, timeout=TIMEOUT)
            if not got.fetched:
                raise stream.StreamError(got.error or got.skipped)
            self._lines = stream.records(st, KIND).lines
        except (stream.StreamError, OSError) as exc:
            self._unread = f"the signed reviews could not be read ({exc})"

    def of(self, head: str) -> tuple[dict | None, str, bool]:
        """(the review signed for ``head`` as a stamp, how it is held, False); or (None, why not, whether the stream
        could not be read: nothing may then be carried past it). Never raises for what a line holds."""
        self._read()
        if self._unread:
            return None, self._unread, True
        keys, good, bad = msg.declared_keys(self.cfg.data)[0], [], []
        for m, _, rec in self._lines:
            if rec.get("head") != head or str(rec.get("repo")).lower() != self.slug.lower():
                continue
            why = self._refused(rec, m, keys)
            if why:
                bad.append(f"{m}'s line counts for nothing: {why}")
            else:
                good.append((_when(rec["at"]), _open(rec), m, rec))
        if not good:
            return None, "; ".join(["no signed review names this head (merge.review_proof: signed; brain review stamp "
                                    "HEAD --note FILE --pr N, on the machine that reviewed it)", *bad[-2:]]), False
        _, left, m, rec = max(good, key=lambda x: x[:3])
        return ({"head": head, **{k: rec[k] for k in COUNTS}, "open": left, "by": m, "pr": rec["pr"],
                 "note_sha256": rec["note"]}, f"signed by {m}, note {rec['note'][:12]}", False)

    def _refused(self, rec: dict, m: str, keys: dict) -> str:
        if not well_formed(rec):
            return "it is malformed"
        if _when(rec["at"]) > self.now + AHEAD:
            return f"it is dated {rec['at']}, ahead of this machine's clock"
        ok, why = _verified(rec, m, keys)
        return "" if ok else why or "its signature does not verify"


def refusal(cfg: config.Config | None, pr: str, note: str, github: bool) -> str:
    """Why ``brain review stamp`` may not record this review, '' when it may: under ``signed``, a pull request's review
    comes with its note. Said before anything is written."""
    if signed(cfg) and pr and github and not note.strip():
        return ("config.json merge.review_proof is signed: a pull request's review is recorded with its note "
                "(--note FILE), which the signed line names by its digest")
    return ""


__all__ = ["FIELDS", "KIND", "MODES", "NAMESPACE", "Proofs", "V", "mode", "note_digest", "refusal", "send", "signed"]
