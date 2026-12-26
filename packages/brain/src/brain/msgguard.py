"""The owner's guard and the screen of brain.msg (wi-brain-agent-threads, wi-brain-msg-header-screen; threat T30).

**The owner's guard** (:func:`speaks_as_owner`): a text that puts an approval in the owner's mouth (``<owner>
approved``, ``<owner> a dit go``), claims it (``approved by the owner``, ``validé par <owner>``), speaks on their behalf
(``on behalf of``, ``au nom de``) or writes a line in their name (``<owner>: ...``). brain.msg refuses such a message
before its seal (brain.msg.refuse_text) and holds it back at read.

**The screen** (:func:`screen_text`): the secret scan (brain.secretscan) and the owner's guard, run at read on what a
reader shows as text, since a line may come from a writer other than this engine: the body when it is opened
(brain.msg.screen), and the headers a reader shows without opening it (:func:`screen_headers`: the subject, the
thread, the item and the project, in the SessionStart notice, ``brain msg inbox``, ``list``, ``read``, ``thread`` and
``brain queue``; :func:`screen_identity`: who wrote it and where it goes, ``from``'s fields, each recipient's id,
``via`` and ``reply_to``, wi-brain-msg-clear-headers-screen). A header held back is said so, never printed. Standard
library only.
"""

from __future__ import annotations

import re

from . import secretscan

# the approval verbs a message may not put in the owner's mouth (English and French)
_APPROVE = (r"(?:approves?|approved|has\s+approved|agrees?|agreed|signed\s+off|said\s+(?:yes|go)|says\s+(?:yes|go)|"
            r"authori[sz]e[sd]?|validated?|valide|a\s+valid[ée]|approuve|a\s+approuv[ée]|est\s+d'accord|"
            r"a\s+dit\s+(?:oui|go)|dit\s+(?:oui|go)|autorise|a\s+autoris[ée]|(?:a\s+)?donn[ée]\s+son\s+(?:go|accord))")
_BY = (r"(?:approved|validated|authori[sz]ed|signed\s+off|approuv[ée]e?s?|valid[ée]e?s?|autoris[ée]e?s?)\s+"
       r"(?:by|par)")
_FOR = r"(?:on\s+behalf\s+of|in\s+the\s+name\s+of|au\s+nom\s+de|pour\s+le\s+compte\s+de|de\s+la\s+part\s+de)"

OWNER_WORDS = ("the owner", "owner", "le propriétaire", "la propriétaire")


def _person_names(cfg_data: dict | None) -> list[str]:
    """The owner's own names (config.json identity owner and display_name), two characters at least."""
    ident = (cfg_data or {}).get("identity") if isinstance(cfg_data, dict) else None
    out = []
    if isinstance(ident, dict):
        for k in ("owner", "display_name"):
            v = ident.get(k)
            if isinstance(v, str) and len(v.strip()) >= 2:
                out.append(v.strip())
    return out


def _owner_names(cfg_data: dict | None) -> list[str]:
    return [*OWNER_WORDS, *_person_names(cfg_data)]


def _alternation(names: list[str]) -> str:
    return "|".join(re.escape(n) for n in sorted(set(names), key=len, reverse=True))


def speaks_as_owner(text: str, cfg_data: dict | None = None) -> str:
    """Why ``text`` speaks as the owner or claims their approval ('' when it does not). A line that starts with the
    owner's own name and a colon is their voice; one that starts with the word ``owner:`` is a field (YAML)."""
    names = _alternation(_owner_names(cfg_data))
    person = _alternation(_person_names(cfg_data))
    checks = [(rf"(?<![\w-])(?:{names})\s+{_APPROVE}(?![\w-])", "puts an approval in the owner's mouth"),
              (rf"(?<![\w-]){_BY}\s+(?:{names})(?![\w-])", "claims the owner's approval"),
              (rf"(?<![\w-]){_FOR}\s+(?:{names})(?![\w-])", "speaks on the owner's behalf")]
    if person:
        checks.append((rf"(?m)^\s*(?:{person})\s*:\s*\S", "speaks as the owner (a line in their name)"))
    for rx, why in checks:
        if re.search(rx, text or "", re.IGNORECASE):
            return why
    return ""


SCREENED = ("subject", "thread", "item", "project")   # the clear headers a reader shows (wi-brain-msg-header-screen)
SLUG_FIELDS = ("thread", "item", "project")   # slug-shaped: the owner's guard reads their separators as spaces


def owner_why(text: str, cfg_data: dict | None = None, slug_form: bool = False) -> str:
    """:func:`speaks_as_owner` on ``text`` as written and, for a slug-shaped value (``slug_form``: a thread, an item,
    a project), again with its separators read as spaces (``ada-approved-the-merge`` speaks like ``Ada approved the
    merge``). Free text (a subject, a body) is read as written only: its ``.`` ends a sentence and joins nothing
    (``I asked the owner. Agreed on the plan`` claims no approval); a seat's ``/`` is a separator too. The write
    (brain.msg.build) and the read (:func:`screen_text`) check the same form, so a message the write accepts is never
    held back at read."""
    text = str(text or "")
    for t in (text, re.sub(r"[-_./]+", " ", text)) if slug_form else (text,):   # '/': a seat's separator
        why = speaks_as_owner(t, cfg_data)
        if why:
            return why
    return ""


def screen_text(text: str, cfg_data: dict | None = None, slug_form: bool = False) -> str:
    """Why ``text`` (a header or a body, as written: never collapsed first) may not be shown, '' when it may: the
    guards of the write, the secret scan and the owner's guard (:func:`owner_why`, ``slug_form`` for a slug-shaped
    value), run again at read, since a line may come from a writer other than this engine."""
    text = str(text or "")
    hits = secretscan.scan_lines(text)
    if hits:
        return f"matches a secret pattern ({hits[0][1]})"
    why = owner_why(text, cfg_data, slug_form)
    return f"{why}, and a message never carries the owner's approval" if why else ""


def screen_headers(values: dict, cfg_data: dict | None = None, origins=()) -> tuple[dict, dict[str, str]]:
    """(``values`` with each header of :data:`SCREENED` that may not be shown set to None, why each is held back):
    the screen a body gets when it is opened, run on the headers every reader shows without opening it (the
    SessionStart notice, ``brain msg inbox`` and ``list``, ``read`` and ``thread``, ``brain queue``), each as written,
    and on the headers a message is sent with (brain.msg.build). A thread that is the slug of a subject, its own or
    one of ``origins`` (the subjects of the messages its thread is read through: brain.msg.Board.chain), takes that
    subject's verdict, since a slug joins the subject's sentences: held back with a subject held back, shown with one
    shown; any other thread, an item or a project is screened as a slug (:data:`SLUG_FIELDS`)."""
    from .msg import slug
    out, held = dict(values), {}
    for k in SCREENED:
        v = str(values.get(k) or "")
        if not v:
            continue
        subjects = (values.get("subject"), *origins) if k == "thread" else ()
        sources = [str(s) for s in subjects if s and v == slug(str(s))]
        if any(screen_text(s, cfg_data) for s in sources):
            out[k], held[k] = None, "its thread is the slug of a subject held back"
            continue
        why = screen_text(v, cfg_data, slug_form=k in SLUG_FIELDS and not sources)
        if why:
            out[k], held[k] = None, f"its {k} {why}: held back"
    return out, held


IDENTITY = ("from", "to", "via", "reply_to", "at", "sealed_to")   # who, where, when (wi-brain-msg-clear-headers-screen)


def _identity_label(key: str) -> str:
    """How a held back identity header is named: ``from.seat`` -> its sender's seat, ``to`` -> a recipient."""
    head, _, field = key.partition(".")
    named = {"to": "a recipient", "at": "its time", "sealed_to": "a key it is sealed to", "reply_to": "its reply_to"}
    return {"from": f"its sender's {field}", "via": f"its via {field}"}.get(head, named.get(key, f"its {key}"))


def screen_identity(rec: dict, cfg_data: dict | None = None) -> tuple[dict, dict[str, str]]:
    """(the headers of :data:`IDENTITY` that ``rec`` holds, each value that may not be shown set to None; why each is
    held back, keyed ``from.<field>``, ``to``, ``via.<field>``, ``reply_to``, ``at``, ``sealed_to``): the screen
    :func:`screen_headers` runs on the subject, run on who wrote a message, where it goes and when, which every reader
    shows without opening it (the sender's seat and agent and the time in the SessionStart notice, ``brain msg inbox``,
    ``list``, ``read``, ``thread`` and ``brain queue``, each recipient's fields, ``via``, ``reply_to`` and the keys its
    body is sealed to, ``seal.to`` shown as ``sealed_to``, in their ``--json`` rows), and at send (brain.msg.build).
    Each value is screened as a slug (:func:`owner_why`, ``slug_form``): an identifier joins words with its
    separators, never ends a sentence. A value that is not text is screened as its text and kept as it is when
    shown; a field outside these shapes (``from`` not an object) is left to the reader's own checks
    (brain.msg.problems)."""
    s = _IdentityScreen(cfg_data)
    out: dict = {k: s.fields(k, rec[k]) for k in ("from", "via") if k in rec}
    if "to" in rec:
        to = rec["to"]
        out["to"] = [s.fields("to", r, flat=True) for r in to] if isinstance(to, list) else to
    out.update({k: s.one(k, rec[k]) for k in ("reply_to", "at") if k in rec})
    if "seal" in rec:   # every shape another writer may give seal.to, as sealed_to lists it
        out["sealed_to"] = [s.one("sealed_to", t) for t in sealed_to(rec)]
    return out, s.held


class _IdentityScreen:
    """:func:`screen_identity`'s values one by one, each held back noted once in :attr:`held` by its key."""

    def __init__(self, cfg_data: dict | None):
        self.cfg_data, self.held = cfg_data, {}

    def one(self, key: str, v):
        """``v`` as shown: None when held back (its text, ``repr`` for a value that is not text, read as a slug)."""
        if v is None or v == "":
            return v
        why = screen_text(v if isinstance(v, str) else repr(v), self.cfg_data, slug_form=True)
        if not why:
            return v
        self.held.setdefault(key, f"{_identity_label(key)} {why}: held back")
        return None

    def fields(self, key: str, v, flat: bool = False):
        """An object's fields each screened (keyed ``<key>.<field>``, or ``key`` alone when ``flat``: a recipient);
        ``from`` that is not an object is kept for the reader's checks, any other value screened whole."""
        if isinstance(v, dict):
            return {f: self.one(key if flat else f"{key}.{f}", x) for f, x in v.items()}
        return v if key == "from" or flat else self.one(key, v)


def shown_seat(frm, held: dict[str, str] | None = None) -> str:
    """The sender's seat as a reader prints it from :func:`screen_identity`'s ``from``: ``(seat held back)`` when
    held back, ``?`` when none; a Claude project's or a machine's name when it wrote through the courier
    (brain.courier), which has no seat."""
    if (held or {}).get("from.seat"):
        return "(seat held back)"
    for by in ("project", "machine"):
        if isinstance(frm, dict) and not frm.get("seat") and by in frm:
            return f"{by}:{frm[by] or '(held back)'}"
    return str((frm or {}).get("seat") or "?") if isinstance(frm, dict) else "?"


def sealed_to(rec: dict) -> list:
    """The keys a line's body is sealed to, as a list whatever another writer put in ``seal.to`` (a lone value is
    one key, never split into characters; a seal that is not an object holds none)."""
    seal = rec.get("seal")
    to = seal.get("to") if isinstance(seal, dict) else None
    out = list(to) if isinstance(to, list) else [to] if to not in (None, "") else []
    parts = seal.get("parts") if isinstance(seal, dict) else None
    for p in parts if isinstance(parts, list) else ():   # a part's keys, should a writer leave them out of ``to``
        pto = p.get("to") if isinstance(p, dict) else None
        for k in pto if isinstance(pto, list) else [pto] if pto not in (None, "") else []:
            if k not in out:
                out.append(k)
    return out


def shown_how(how: str, cfg_data: dict | None = None) -> str:
    """How a message reaches its reader (brain.msg.addressed's ``kind:id``) as a reader prints it: the id screened
    like every recipient's (:func:`screen_identity`), ``kind:(held back)`` when it may not be shown."""
    kind, sep, ident = str(how or "").partition(":")
    if not sep:
        return how
    _, held = screen_identity({"to": [{"kind": kind, "id": ident}]}, cfg_data)
    return f"{kind}:(held back)" if held else how
