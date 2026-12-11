"""The owner's guard and the screen of brain.msg (wi-brain-agent-threads, wi-brain-msg-header-screen; threat T30).

**The owner's guard** (:func:`speaks_as_owner`): a text that puts an approval in the owner's mouth (``<owner>
approved``, ``<owner> a dit go``), claims it (``approved by the owner``, ``validé par <owner>``), speaks on their behalf
(``on behalf of``, ``au nom de``) or writes a line in their name (``<owner>: ...``). brain.msg refuses such a message
before its seal (brain.msg.refuse_text) and holds it back at read.

**The screen** (:func:`screen_text`): the secret scan (brain.secretscan) and the owner's guard, run at read on what a
reader shows as text, since a line may come from a writer other than this engine: the body when it is opened
(brain.msg.screen), and the headers a reader shows without opening it (:func:`screen_headers`: the subject, the
thread and the item, in the SessionStart notice, ``brain msg inbox``, ``list``, ``read``, ``thread`` and ``brain
queue``). A header held back is said so, never printed. Standard library only.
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


SCREENED = ("subject", "thread", "item")   # the clear headers a reader shows as text (wi-brain-msg-header-screen)


def owner_why(text: str, cfg_data: dict | None = None) -> str:
    """:func:`speaks_as_owner` on ``text`` as written, then with a slug's separators read as spaces (so
    ``ada-approved-the-merge`` speaks like ``Ada approved the merge``): the one form the write (brain.msg.refuse_text)
    and the read (:func:`screen_text`) both check, so a message the write accepts is never held back at read."""
    text = str(text or "")
    for t in (text, re.sub(r"[-_.]+", " ", text)):
        why = speaks_as_owner(t, cfg_data)
        if why:
            return why
    return ""


def screen_text(text: str, cfg_data: dict | None = None) -> str:
    """Why ``text`` (a header or a body, as written: never collapsed first) may not be shown, '' when it may: the
    guards of the write, the secret scan and the owner's guard (:func:`owner_why`), run again at read, since a line
    may come from a writer other than this engine."""
    text = str(text or "")
    hits = secretscan.scan_lines(text)
    if hits:
        return f"matches a secret pattern ({hits[0][1]})"
    why = owner_why(text, cfg_data)
    return f"{why}, and a message never carries the owner's approval" if why else ""


def screen_headers(values: dict, cfg_data: dict | None = None, origins=()) -> tuple[dict, dict[str, str]]:
    """(``values`` with each header of :data:`SCREENED` that may not be shown set to None, why each is held back):
    the screen a body gets when it is opened, run on the headers every reader shows without opening it (the
    SessionStart notice, ``brain msg inbox`` and ``list``, ``read`` and ``thread``, ``brain queue``), each as written.
    A thread that is the slug of a subject held back, its own or one of ``origins`` (the subjects of the messages its
    thread is read through: brain.msg.Board.chain), is held back with it."""
    out, held = dict(values), {}
    for k in SCREENED:
        v = values.get(k)
        if not v:
            continue
        why = screen_text(str(v), cfg_data)
        if why:
            out[k], held[k] = None, f"its {k} {why}: held back"
    thread = values.get("thread")
    if thread and "thread" not in held:
        from .msg import slug
        for s in (values.get("subject"), *origins):
            if s and str(thread) == slug(str(s)) and screen_text(str(s), cfg_data):
                out["thread"], held["thread"] = None, "its thread is the slug of a subject held back"
                break
    return out, held
