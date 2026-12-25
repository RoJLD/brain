"""A session's question to the owner left unanswered (wi-brain-archive-gate, wi-brain-queue-session-asks), read from
its Claude Code transcript (``~/.claude/projects/<project>/<session>.jsonl``) at zero token, read only.

A session asks the owner in three ways: the wrap-up's ``ask`` (the box under its last message), a question tool
(``AskUserQuestion``) still open, or a closing message whose last line is a question. Nothing else records it: a
session archived while it waited loses the question. This module says which question, if any, a transcript still
waits on:

- a wrap-up with an ``ask`` (or marked ``blocked``) sets the pending question; a later wrap-up without one clears it
  only in a turn another session's message started (``peer``: an answer relayed by its coordinator, say): a turn a
  notice started (a child's report, a background task's end, the app's reminder) leaves the question pending, since a
  session rarely asks again what it asked before (a coordinator's question was seen to stay unanswered over three
  such turns);
- a wrap-up whose one action is the session's own archive (the app's mark, never its words; and not ``blocked``) asks
  nothing: an earlier question goes on waiting, but one that waited when another session's message made the turn, as
  above, and so does a question that ends the turn's last message, unless it is that same question again. Its own is
  dropped only when its words offer the archive and nothing else (:func:`plain_offer`); any other (« do I roll it
  back, or archive? ») is kept with ``offer``: ``brain queue`` lists it, the archive gate lets it pass and says so;
- a question tool's call sets it, its answer (the tool's result) clears it;
- a turn with no wrap-up whose last line is a question sets it (``closing``), in an interactive session only: a
  session every prompt of which a program wrote (``turnOrigin`` ``sdk``) asks no one;
- a message from the owner clears it, whatever it says. Only the owner's own message counts: a user record whose
  ``turnOrigin`` (or ``origin.kind``) is ``human``, not ``isMeta`` nor a compaction summary, with text left once the
  app's ``<system-reminder>`` blocks are taken out. A message from another session (``peer``), a background task's
  notice, the app's own reminders (``host_synthetic``) or a scheduled run never answer the owner's question. A
  message delivered while the session worked is not a user record but an ``attachment`` of type ``queued_command``
  (its ``origin.kind``): the owner's answers too, another session's makes the turn a relayed answer's.
  Transcripts written before ``turnOrigin`` existed fall back on the text: a prompt that does not start with ``<`` or
  ``[`` and is not « Another Claude session ... ».

:func:`waiting` reads the same transcript for a reader to whom a doubt is a question (the archive's chain,
brain.guards; :class:`_Strict`): each question asked stays open until the owner's own message, signed as theirs, and a
question tool's also until its own answer (never an error's, nor a dismissal's); another session's message answers
nothing, nor does a later wrap-up; a question above the archive button waits; and so does any question mark, outside
code and links, in any text or recap since that message (:func:`questions_in`). It says when the owner last spoke too.

The format is not a public API (brain.transcript): every field is read with a default, an unknown record skipped.

:func:`pending` reads one transcript's tail, then more of it until the tail settles the answer. A tail does when it
holds a record that decides (an owner's message, a wrap-up, a question tool, a closing question), and no later closing
question in a session it does not show to be interactive: the part before may show it. One record is held at a time, and
only those that may count are parsed (:func:`_counts`): a long session's transcript passes 400 MB, four fifths of it
copies of the requests sent to the model, and the archive guard reads it inside its deadline
(wi-brain-archive-gate-transcript-scaling). :func:`of_host` maps the desktop app's ``local_`` id to its transcript
through the app's own file (brain.sessions). :func:`recent` lists the pending questions of every transcript written in
the last days, cached by file and stat (``<BRAIN_HOME>/cache/asks.json``); the guards pass ``cached=False`` since a
session may write the cache.
"""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from pathlib import Path

from . import paths

WRAP_UP = "mcp__ccd_turn__wrap_up"
ASK_TOOLS = ("AskUserQuestion",)
OWNER_ORIGINS = ("human",)
PEER_ORIGINS = ("peer",)
CLEARING_ORIGINS = ("human", "peer")   # the turns whose wrap-up without a question clears the pending one
PROGRAM_ORIGINS = ("sdk",)   # a prompt a program wrote (claude -p, an SDK run): no one reads its questions
COMPACT = "This session is being continued from a previous conversation"
TAILS = (256 * 1024, 4 * 1024 * 1024, 64 * 1024 * 1024)   # the tails read before the whole file, in bytes
TEXT_MAX = 600   # a question kept, at most (characters)
CACHE_V = 2   # 2: a wrap-up that only offers the archive is no question; one that asks more is marked offer
DISMISSED = "[User dismissed"   # what the app answers for a question the owner closed without an answer
# the words that offer the archive and ask nothing else, in English and in French: any other word may be a question; and
# what may be said before it, that all is done (« archive everything » is another question)
_OFFER_WORDS = frozenset("""archive archiver archived archivée this the session it i shall should can may do you want me
    to now here cette la l on j je peut puis dois maintenant ici""".split())
_DONE_RE = re.compile(r"\b(?:all (?:is )?(?:done|finished)|everything (?:is |s )?(?:done|finished)|"
                      r"(?:tout|c) est (?:terminé|fini))\b")
_REMINDER_RE = re.compile(r"<system-reminder>.*?(?:</system-reminder>|\Z)", re.S)
_QUESTION_END = ("?", "？")
_MARKS = tuple(m.encode() for m in (WRAP_UP, *ASK_TOOLS))   # the tools whose call the reader follows
# a record's kind, when it is the record's first key; a tool's result, by the first block of the message's content.
# A quote inside a JSON string is escaped, so no text of a message can spell either
_KIND_RE = re.compile(rb'\{\s*"type"\s*:\s*"([^"\\]*)"')
_RESULT_RE = re.compile(rb'"message"\s*:\s*\{\s*(?:"role"\s*:\s*"user"\s*,\s*)?"content"\s*:\s*\[\s*\{\s*'
                        rb'(?:"tool_use_id"\s*:\s*"[^"\\]*"\s*,\s*)?"type"\s*:\s*"tool_result"')
_MESSAGE_RE = re.compile(rb'"message"\s*:\s*\{')
# a name the reader compares, spelled with an escape: a letter as \uXXXX, a lone surrogate, a quote
_ESCAPED_RE = re.compile(rb'"(?:type|name|tool_use_id)"\s*:\s*"[^"\\]*\\')
# a mark in a closed code block, a code span or a link asks nothing; the one after a link is the sentence's
_QUOTED_RE = re.compile(r"^ {0,3}(```|~~~)[^`\n]*\n(?:.*?\n)?? {0,3}\1|`[^`\n]*`|"
                        r"https?://[^\s)\]>]*[^\s)\]>?？.,;:!]", re.M | re.S)
_SENTENCE_RE = re.compile(r"(?<=[?？])|(?<=[.!])\s+|\n")


def _content(rec: dict):
    msg = rec.get("message")
    return msg.get("content") if isinstance(msg, dict) else None


def _blocks(rec: dict) -> list[dict]:
    content = _content(rec)
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _text(rec: dict) -> str:
    content = _content(rec)
    if isinstance(content, str):
        return content
    return "\n".join(str(b.get("text") or "") for b in _blocks(rec) if b.get("type") == "text")


def _origin(rec: dict) -> str:
    o = rec.get("turnOrigin")
    if not o and isinstance(rec.get("origin"), dict):
        o = rec["origin"].get("kind")
    return str(o or "")


def cut(text: str, n: int = TEXT_MAX) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def is_prompt(rec: dict) -> bool:
    """A user record that is a prompt (an owner's message, another session's, a notice), not a tool's result."""
    return rec.get("type") == "user" and not any(b.get("type") == "tool_result" for b in _blocks(rec))


def owner_message(rec: dict) -> bool:
    """Whether ``rec`` is a message the owner typed (the module docstring)."""
    if not is_prompt(rec) or rec.get("isMeta") or rec.get("isCompactSummary"):
        return False
    text = _text(rec)
    left = _REMINDER_RE.sub("", text).strip()
    if not left or left.startswith(COMPACT):
        return False
    origin = _origin(rec)
    if origin:
        return origin in OWNER_ORIGINS
    head = text.strip()
    return not head.startswith(("<", "[")) and "Another Claude session" not in head[:80]


def _peer_text(rec: dict) -> bool:
    """A message another session sent, by its text (a transcript before ``turnOrigin``)."""
    return _text(rec).lstrip().startswith("Another Claude session")


def closing_question(text: str) -> str:
    """The last line of a final message when it is a question, '' otherwise."""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    last = lines[-1].rstrip("*_` ")
    return lines[-1] if last.endswith(_QUESTION_END) else ""


def _same_words(a: str, b: str) -> bool:
    a, b = (" ".join(x.strip(" *_`").split()).casefold() for x in (a, b))
    return a == b


def plain_offer(text: str) -> bool:
    """Whether a question's words offer the session's archive and nothing else (:data:`_OFFER_WORDS`)."""
    said = " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).casefold()))
    words = _DONE_RE.sub(" ", said).split()
    return any(w.startswith("archiv") for w in words) and all(w in _OFFER_WORDS for w in words)


def questions_in(text: str, archive: bool = False) -> str:
    """The sentences of ``text`` that hold a question mark, wherever they stand, each once, '' when none. ``archive``:
    its wrap-up drew the archive button, so the plain offer of it asks nothing."""
    said = dict.fromkeys(x.strip(" *_") for x in _SENTENCE_RE.split(text))
    return " ".join(x for x in said if any(m in x for m in _QUESTION_END) and not (archive and plain_offer(x)))


def offers_archive(inp: dict) -> bool:
    """Whether a wrap-up draws the session's own archive alone: its one action is the app's ``archive`` (a second
    button, or a reply, is a question to answer), and the session does not say it is blocked."""
    actions = inp.get("actions")
    return isinstance(actions, list) and len(actions) == 1 and isinstance(actions[0], dict) and \
        actions[0].get("action") == "archive" and not inp.get("blocked")


class _Reader:
    """The pending question along the records, oldest first (the module docstring)."""

    def __init__(self) -> None:
        self.pending: dict | None = None
        self.offer: dict | None = None     # a real question above the archive button: it holds no gate
        # what is pending is the same whatever came before the first record read (a tail's cut): a record that decides
        # was seen after the first prompt, and no closing question since that only an interactive session asks
        self.settled = False
        self.interactive = False
        self.started = False          # a prompt was seen: what came before it in a tail is a cut turn
        self.turn_wrap = False
        self.turn_archive = False     # its last wrap-up draws the archive alone,
        self.turn_offer = ""          # with this question above it,
        self.turn_real: dict | None = None   # kept when it is more than the plain offer
        self.turn_before: tuple = (None, None)   # what waited (pending, offer) when the message that made it came
        self.turn_text = ""
        self.turn_at = ""
        self.turn_origin = ""
        self.open_tools: set[str] = set()

    def _set(self, pending: dict | None) -> None:
        self.pending, self.offer, self.settled = pending, None, True

    def _closing(self) -> str:
        """The question the turn's last message ends on, '' when none."""
        q = closing_question(self.turn_text) if not self.turn_wrap else ""
        return "" if self.turn_offer and _same_words(q, self.turn_offer) else q   # the offer of the archive, said again

    def _close_turn(self) -> None:
        q = self._closing() if self.started else ""
        if q and self.interactive:
            self._set({"kind": "closing", "text": cut(q), "at": self.turn_at, "blocked": False})
            self.offer = self.turn_real   # asked in the same turn: the queue shows both
        elif q:
            self.settled = False
        self.turn_wrap, self.turn_archive, self.turn_offer, self.turn_real = False, False, "", None
        self.turn_text, self.turn_at = "", ""

    def _says(self, text: str, at: str) -> None:
        """A text of the turn: the last one is its message."""
        self.turn_text, self.turn_at = text, at

    def take(self, rec) -> None:
        """:meth:`feed`, a record of an unexpected shape skipped."""
        if isinstance(rec, dict):
            try:
                self.feed(rec)
            except (AttributeError, TypeError, ValueError):
                pass

    def feed(self, rec: dict) -> None:
        kind = rec.get("type")
        if kind == "user":
            (self._prompt if is_prompt(rec) else self._results)(rec)
        elif kind == "attachment":
            self._queued(rec.get("attachment"), str(rec.get("timestamp") or ""))
        elif kind == "assistant" and self.started:
            at = str(rec.get("timestamp") or "")
            for b in _blocks(rec):
                if b.get("type") == "tool_use":
                    self._tool(b, at)
                elif b.get("type") == "text" and str(b.get("text") or "").strip():
                    self._says(str(b.get("text")), at)

    def _queued(self, att, at: str) -> None:
        """A message delivered while the session worked (an ``attachment`` record of type ``queued_command``, never a
        user record): the owner's own (``origin.kind`` human) answers the question; another session's makes the turn
        a relayed answer's."""
        if not isinstance(att, dict) or att.get("type") != "queued_command" or not self.started:
            return
        origin = att.get("origin").get("kind") if isinstance(att.get("origin"), dict) else ""
        if origin in OWNER_ORIGINS:
            self._queued_owner(att.get("prompt"), at)
        elif origin in PEER_ORIGINS:
            self.turn_origin, self.turn_before = "peer", (self.pending, self.offer)

    def _queued_owner(self, prompt, at: str) -> None:
        text = _REMINDER_RE.sub("", str(prompt or "")).strip()
        if text and not text.startswith(COMPACT):
            self._set(None)
            if self.turn_offer:   # what this turn said above the archive button, or under it: answered too
                self.turn_text, self.turn_real = "", None

    def _results(self, rec: dict) -> None:
        """A question tool's answer clears its question."""
        for b in _blocks(rec):
            tid = str(b.get("tool_use_id") or "")
            if b.get("type") != "tool_result" or tid not in self.open_tools:
                continue
            self.open_tools.discard(tid)
            self._answer(tid, b, rec)

    def _answer(self, tid: str, b: dict, rec: dict) -> None:
        if self.pending and self.pending.get("tool_use_id") == tid:
            self.pending = None   # and settled as before: a closing question dropped since may be what waits

    def _prompt(self, rec: dict) -> None:
        """A prompt ends the turn before it; the owner's own clears the question."""
        origin = _origin(rec)
        peer_ = origin in PEER_ORIGINS or _peer_text(rec)
        if rec.get("isMeta") and not origin and not peer_:   # a skill's text, a usage notice: inside the turn
            return
        if self.started:
            self._close_turn()
        self.started = True
        self.turn_origin = "peer" if peer_ else origin
        self.turn_before = (self.pending, self.offer)
        self.interactive = self.interactive or origin not in PROGRAM_ORIGINS
        if not peer_:
            self._spoken(rec, origin)

    def _spoken(self, rec: dict, origin: str) -> None:
        if owner_message(rec):
            self._set(None)

    def _wrap(self, inp: dict, at: str) -> None:
        """A wrap-up: its question (or its blocked recap) waits; without one, it clears only a relayed answer's turn.
        One that draws the archive alone asks nothing that waits (:meth:`_offered`)."""
        ask, blocked, recap = str(inp.get("ask") or ""), bool(inp.get("blocked")), str(inp.get("recap") or "")
        self.turn_archive, self.turn_offer, self.turn_real = offers_archive(inp), "", None
        q = {"kind": "wrap-up", "text": cut(ask or recap), "at": at, "blocked": blocked, "recap": cut(recap, 300)}
        self.turn_wrap = not (self.turn_archive and ask)
        if not self.turn_wrap:
            self.turn_offer = ask
            self._offered(q, plain_offer(ask))
        elif ask or blocked:
            self._set(q)
        elif self.turn_origin in CLEARING_ORIGINS:
            self._set(None)

    def _offered(self, q: dict, plain: bool) -> None:
        """A question above the archive button alone: an answer relayed to what waited before the turn clears it, as a
        wrap-up without a question does; its own, when it is more than the plain offer, is kept apart (``offer``)."""
        if self.turn_origin in PEER_ORIGINS:
            pending, offer = (now if now is not before else None for now, before in zip(
                (self.pending, self.offer), self.turn_before))
            self._set(pending)
            self.offer = offer
        if not plain:
            self.offer = self.turn_real = {**q, "offer": True}

    def _tool(self, b: dict, at: str) -> None:
        """A wrap-up or a question tool's call."""
        name, inp = str(b.get("name") or ""), b.get("input") if isinstance(b.get("input"), dict) else {}
        if name == WRAP_UP:
            self._wrap(inp, at)
        elif name in ASK_TOOLS:
            qs = inp.get("questions") if isinstance(inp.get("questions"), list) else []
            tid = str(b.get("id") or "")
            self.open_tools.add(tid)
            self._set({"kind": "question", "at": at, "blocked": True, "tool_use_id": tid,
                       "text": cut(" / ".join(str(q.get("question") or "") for q in qs if isinstance(q, dict)))})

    def _waits(self) -> list[dict]:
        """What waits, the one that decides first."""
        return [q for q in (self.pending, self.offer) if q]

    def end(self) -> dict | None:
        if self.started:
            self._close_turn()
        waits = self._waits()
        if not waits:
            return None
        text = cut(" / ".join(dict.fromkeys(q["text"] for q in waits)))
        # the newest one's time: brain queue done stamps what was asked before, and a new question is listed again
        return {**{k: v for k, v in waits[0].items() if k != "tool_use_id"}, "text": text,
                "at": max(q["at"] for q in waits)}


class _Strict(_Reader):
    """:func:`waiting`'s reading, where a doubt is a question: each one asked stays open until the owner's own message,
    signed as theirs, and a question tool's also until its own answer, whatever came after."""

    def __init__(self) -> None:
        super().__init__()
        self.interactive = True            # in doubt, someone reads it
        self.open: list[dict] = []
        self.spoken = False                # the owner's own message was seen: nothing before it waits
        self.owner_at: str | None = None   # when the owner last spoke, or may have; '' undated, None never

    def _set(self, pending: dict | None) -> None:
        """A question asked; never an answer, which no wrap-up gives (:meth:`_spoke`)."""
        if pending:
            self.open.append({**pending, "kind": "said"} if pending["kind"] == "closing" else pending)

    def _spoke(self, at: str) -> None:
        self.owner_at, self.spoken, self.turn_text = at, True, ""   # what was said before it is answered too
        self.open.clear()

    def _says(self, text: str, at: str) -> None:
        """Every text of the turn that holds a question mark counts, code and links taken out of each: a fence that one
        leaves open hides no other."""
        if any(m in text for m in _QUESTION_END):
            self.turn_text, self.turn_at = f"{self.turn_text}\n\n{_QUOTED_RE.sub(' ', text)}", at

    def _wrap(self, inp: dict, at: str) -> None:
        """:meth:`_Reader._wrap`, its recap a text of the turn like another."""
        super()._wrap(inp, at)
        self._says(str(inp.get("recap") or ""), at)

    def _closing(self) -> str:
        """What the turn's texts ask, whatever its wrap-up says."""
        return questions_in(self.turn_text, self.turn_archive)

    def _spoken(self, rec: dict, origin: str) -> None:
        at = str(rec.get("timestamp") or "")
        if origin and owner_message(rec):
            self._spoke(at)
        elif (origin in OWNER_ORIGINS or not origin) and not rec.get("isMeta") and not rec.get("isCompactSummary"):
            self.owner_at = at   # a picture alone, what the app signs as theirs, or unsigned: theirs, maybe no answer

    def _queued_owner(self, prompt, at: str) -> None:
        text = prompt if isinstance(prompt, str) else "\n".join(
            str(b.get("text") or "") for b in prompt if isinstance(b, dict)) if isinstance(prompt, list) else ""
        left = _REMINDER_RE.sub("", text).strip()
        if left and not left.startswith(COMPACT):
            self._spoke(at)
        else:
            self.owner_at = at

    def _answer(self, tid: str, b: dict, rec: dict) -> None:
        """A question tool's result is the owner's answer when it holds one: not an error (the session's end cut the
        call), nor a question they dismissed."""
        if b.get("is_error"):
            return
        self.owner_at = str(rec.get("timestamp") or "")
        res = rec.get("toolUseResult")
        answers = res.get("answers") if isinstance(res, dict) else None
        if isinstance(answers, dict) and answers and DISMISSED not in json.dumps([answers, b.get("content")]):
            self.open = [o for o in self.open if o.get("tool_use_id") != tid]

    def _offered(self, q: dict, plain: bool) -> None:
        if not plain:
            self._set(q)

    def _waits(self) -> list[dict]:
        return self.open

    def end(self) -> dict | None:
        """:meth:`_Reader.end`. A question a tool asked and got its answer to settles nothing: an earlier one may wait."""
        out = super().end()
        self.settled = self.spoken or bool(self.open)
        return out


def _counts(raw: bytes, open_tools: set[str]) -> bool:
    """Whether the record ``raw`` (one line, not parsed) may change what :class:`_Reader` says; True when in doubt. Not
    one of these: a kind the reader skips; an assistant's record with no text and no call it follows; the result of a
    tool that is no question still open (``open_tools``). It takes the record as Claude Code writes it: each key once
    and spelled without an escape, a message the record's own when it is the only one."""
    m = _KIND_RE.match(raw)
    if m and m.group(1) not in (b"user", b"assistant", b"attachment"):
        return False
    if b"queued_command" in raw:   # a message delivered while the session worked, whatever else its record names
        return True
    if b"\\" in raw and _ESCAPED_RE.search(raw):
        return True
    if b'"user"' not in raw:
        return b'"assistant"' in raw and (b'"text"' in raw or any(mark in raw for mark in _MARKS))
    # the result is the record's own message, not one that another key of it holds
    if _RESULT_RE.search(raw) and b'"assistant"' not in raw and len(_MESSAGE_RE.findall(raw)) == 1:
        return any(tid.encode("utf-8", "surrogatepass") in raw for tid in open_tools)
    return True


def _scan(path: Path, max_bytes: int | None, reader=_Reader) -> tuple[_Reader | None, bool]:
    """(a ``reader`` fed with the complete records of a transcript's last ``max_bytes``, oldest first: the whole file
    for None; whether the file holds more), (None, False) when it cannot be read. One record in memory at a time."""
    r = reader()
    try:
        size = path.stat().st_size
        with open(path, "rb") as fh:
            cut = max_bytes is not None and size > max_bytes
            if cut:
                fh.seek(size - max_bytes)
                fh.readline()   # the record the cut fell in
            for raw in fh:
                if _counts(raw, r.open_tools):
                    r.take(_parsed(raw))
    except OSError:
        return None, False
    return r, cut


def _parsed(raw: bytes):
    """The record of one line, None for a line that is not JSON (one still being written, a block of zeros)."""
    try:
        return json.loads(raw)
    except ValueError:
        return None


def read(records) -> dict | None:
    """The pending question of these records (a whole transcript, oldest first), None when none."""
    return _read(records).end()


def _read(records) -> _Reader:
    """The reader fed with ``records``; a record of an unexpected shape is skipped, never the whole transcript."""
    r = _Reader()
    for rec in records:
        r.take(rec)
    return r


def pending(path: Path) -> dict | None:
    """The question ``path`` (a transcript) still waits on: {kind, text, at, blocked, recap?, offer?}, None when none,
    or when it cannot be read (:func:`waiting` raises then, for a reader to whom « none » lets something through). Its
    tail first (:data:`TAILS`), then the whole file when no tail settles it: the answer is the whole file's."""
    for limit in (*TAILS, None):
        r, cut = _scan(path, limit)
        if r is None:
            return None
        out = r.end()
        if not cut or r.settled:
            return out
    return None


def waiting(path: Path) -> tuple[dict | None, str | None]:
    """(what ``path`` waits on when only the owner's own message answers, None when nothing; when the owner last spoke
    in it: '' when it is not dated, None when they never did), for a reader to whom a doubt is a question (the module
    docstring). An OSError when it cannot be read. Its tail first, as :func:`pending`: a tail settles it once it holds a
    question still open or the owner's own message."""
    for limit in (*TAILS, None):
        r, cut = _scan(path, limit, _Strict)
        if r is None:
            raise OSError(f"{path.name} cannot be read")
        out = r.end()
        if not cut or r.settled:
            break
    return out, r.owner_at


def of_host(host_id: str) -> tuple[str, Path | None]:
    """(the transcript's session id, its path) of the desktop app's session ``host_id`` (its app file's
    ``cliSessionId``), ('', None) when the app's file is not here or names none, (id, None) without a transcript."""
    from . import sessions
    sid = str(sessions.app_meta(host_id).get("session") or "")
    return sid, (paths.find_transcript(sid) if sid else None)


def of_session(host_id: str) -> dict | None:
    """The question the app's session ``host_id`` waits on (:func:`pending` of its transcript), None when none or
    when its transcript is not on this machine."""
    _, f = of_host(host_id)
    return pending(f) if f is not None else None


def cache_file() -> Path:
    return paths.brain_home() / "cache" / "asks.json"


def _load_cache() -> dict:
    try:
        data = json.loads(cache_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data.get("files", {}) if isinstance(data, dict) and data.get("v") == CACHE_V else {}


def _save_cache(files: dict) -> None:
    f = cache_file()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        # ASCII: a question may hold a lone surrogate, which UTF-8 refuses
        tmp.write_text(json.dumps({"v": CACHE_V, "files": files}), encoding="utf-8")
        os.replace(tmp, f)
    except OSError:
        pass


def _cwd(path: Path) -> str:
    """The folder a transcript's session ran in: the ``cwd`` of the last record of its tail that has one."""
    try:
        with open(path, "rb") as fh:
            start = max(path.stat().st_size - TAILS[0], 0)
            fh.seek(start)
            lines = fh.read(TAILS[0]).split(b"\n")[1 if start else 0:]
    except OSError:
        return ""
    for raw in reversed(lines):
        rec = _parsed(raw) if b'"cwd"' in raw else None
        if isinstance(rec, dict) and isinstance(rec.get("cwd"), str) and rec["cwd"]:
            return rec["cwd"]
    return ""


def recent(days: float = 7, now: float | None = None, projects_dir: Path | None = None,
           cached: bool = True) -> list[dict]:
    """The pending questions of the main transcripts written in the last ``days``: [{session, path, cwd, kind, text,
    at, blocked, recap?}], oldest first. A transcript is read again only when its size or time changed
    (:func:`cache_file`), unless ``cached`` is False."""
    now = time.time() if now is None else now
    base = projects_dir or paths.projects_dir()
    if not base.is_dir():
        return []
    cache = _load_cache() if cached else {}
    fresh, out = {}, []
    for f, stamp in _window(base, now - days * 86400):
        hit = cache.get(str(f))
        good = isinstance(hit, dict) and hit.get("stat") == stamp and isinstance(hit.get("ask"), (dict, type(None)))
        entry = hit if good else _entry(f, stamp)
        fresh[str(f)] = entry
        if entry.get("ask"):
            out.append({"session": f.stem, "path": str(f), "cwd": entry.get("cwd") or "", **entry["ask"]})
    if cached and fresh != cache:
        _save_cache(fresh)
    return sorted(out, key=lambda a: a.get("at") or "")


def _window(base: Path, since: float):
    """(transcript, [size, mtime_ns]) of each main transcript under ``base`` written after ``since``."""
    for f in sorted(base.glob("*/*.jsonl")):
        try:
            st = f.stat()
        except OSError:
            continue
        if st.st_mtime >= since:
            yield f, [st.st_size, st.st_mtime_ns]


def _entry(f: Path, stamp: list) -> dict:
    """A transcript's cache entry: its stat, its pending question, its folder when it has one."""
    ask = pending(f)
    return {"stat": stamp, "ask": ask, "cwd": _cwd(f) if ask else ""}
