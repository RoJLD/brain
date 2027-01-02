"""The cockpit's own words in the language of its settings (wi-brain-tui-i18n, UX-7): English, or French from
``words/cockpit-fr.yaml``. What the brain holds (titles, decisions, messages, the commands and their states) is data
and is never translated.

``t("... {n} ...", n=3)`` gives the sentence, its fields filled; a sentence the catalogue lacks stays in English, which a
test refuses. The panels' help is kept apart, by panel, with the first figures of its English text's hash: a help
rewritten in English is shown in English until its French follows, and the test names it.
"""

from __future__ import annotations

import functools
import hashlib
import re
from pathlib import Path

CATALOGUE = Path(__file__).parent / "words" / "cockpit-fr.yaml"
_COUNT = re.compile(r"^(.*?)( \([^()]*\)|: .*)$", re.S)


def lang() -> str:
    from . import cockpit
    return cockpit.lang()


@functools.lru_cache(maxsize=1)
def catalogue() -> dict:
    """{words: {English: French}, help: {panel: {of, what, from, read}}}; empty when the file cannot be read."""
    import yaml

    from . import graph
    try:
        got = graph.load_yaml(CATALOGUE.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        got = {}
    return {"words": (got or {}).get("words") or {}, "help": (got or {}).get("help") or {}}


def t(text: str, **fields) -> str:
    """A sentence of the cockpit's in its language, ``{fields}`` filled."""
    if lang() == "fr":
        text = catalogue()["words"].get(text, text)
    return text.format(**fields) if fields else text


def column(name: str) -> str:
    """A column's title; « column: NAME » in the catalogue when the word alone says something else on a key."""
    return catalogue()["words"].get(f"column: {name}") or t(name) if lang() == "fr" else name


def head(text: str) -> str:
    """A title with what follows it kept: « Unblocks (3) », « Options »."""
    if lang() != "fr":
        return text
    words = catalogue()["words"]
    if text in words:
        return words[text]
    m = _COUNT.match(text)
    return words.get(m.group(1), m.group(1)) + m.group(2) if m else text


def of(english: dict) -> str:
    """What ties a panel's French help to the English one it was written from."""
    return hashlib.sha256("\n".join(english[k] for k in ("what", "from", "read")).encode()).hexdigest()[:10]


def help_of(name: str, english: dict) -> dict:
    """A panel's help in the cockpit's language; its English one while the French is missing or older."""
    got = catalogue()["help"].get(name) if lang() == "fr" else None
    if not got or got.get("of") != of(english):
        return english
    return {**english, **{k: got[k] for k in ("what", "from", "read") if got.get(k)}}
