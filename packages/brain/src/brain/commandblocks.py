"""The commands a detail shows, as blocks (wi-brain-tui-command-blocks; spec cockpit-ux-round2 §4.4): each with the folder
it runs in, its line as its DDR wrote it or quoted for the shell that reads it, the shell that reads them and where it comes from. The
cockpit frames them (brain.tui_blocks), the text view prints them as ``$`` lines; both copy or print what ``text`` gives,
never what the screen wrapped.

``RUN_POLICY`` says, by origin, what the cockpit may do with one beside copying it:

  brain      a ``brain`` command: run after the confirmation that shows it (UX-9);
  installer  install.ps1, or the installer the brain declares: the same;
  guard      a call a guard refused: run only by an allowlist of shapes (APPLY-1), which this engine does not have:
             copied, and a terminal opened in its folder;
  session    any other command a session wrote: never run from here, whoever confirms: copied, and a terminal opened in
             its folder with nothing typed in it;
  quoted     a command quoted in a text (how to answer, more of the same): copied only.
"""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import asdict, dataclass
from pathlib import Path

from . import detail, termtext

RUN_POLICY = {"brain": "confirm", "installer": "confirm", "guard": "allowlist", "session": "never", "quoted": "copy"}
WHY_NOT = {"guard": "a guard refused this call: the cockpit does not run it. Copy it, or open a terminal in its folder.",
           "session": "a session wrote this command: the cockpit runs brain and the brain's installer only. Copy it, or "
                      "open a terminal in its folder.",
           "quoted": "quoted in the text: copy it."}
QUOTED_IN = ("How",)   # the sections whose sentences quote a command
_TICKS = re.compile(r"`([^`\n]+)`")
_ARG = re.compile(r"^(?:-{1,2}[\w-]+(?:=\S+)?|<[^>]+>|\[[^\]]+\]|[A-Z][A-Z|_.]*|\d+|\S*[-_./\\:=|]\S*)$")


@dataclass
class Block:
    title: str            # what the command does, or where it is quoted
    lines: list[str]      # as typed, one command each
    cwd: str = ""         # the folder it runs in ('' anywhere)
    origin: str = "quoted"
    action: str = ""      # the detail's action that runs it (answer, done, apply)
    shell: str = ""       # powershell or sh: the one its words are written for
    altered: str = ""     # the word of it that this shell would change: shown, run from here, never copied

    @property
    def text(self) -> str:
        """What is copied: the commands, one a line."""
        return "\n".join(self.lines)

    @property
    def runs(self) -> bool:
        return bool(self.action) and RUN_POLICY[self.origin] == "confirm"


_BARE = re.compile(r"[\w+=:./\\-]+")       # words PowerShell reads as they are
_QUOTES = re.compile("(['\u2018\u2019\u201a\u201b])")   # what closes a single quote there, curly ones included


def line_of(words: list[str], shell: str) -> str:
    """``words`` typed for ``shell`` so that it reads these words and nothing else: no expansion, no second command. What
    Windows PowerShell then hands to a program may still differ: :func:`altered`."""
    if shell != "powershell":
        return shlex.join(words)
    said = [w if _BARE.fullmatch(w) else "'" + _QUOTES.sub(r"\1\1", w) + "'" for w in words]
    return ("& " if said and said[0][:1] == "'" else "") + " ".join(said)


def altered(words: list[str], shell: str) -> str:
    """The first word that Windows PowerShell 5.1 would not hand whole to a program, '' when there is none: it passes a
    double quote as it is, drops an empty word, and lets a last backslash join the quote it puts around a space."""
    if shell != "powershell" or words[:1] and words[0].lower().endswith(".ps1"):   # a script gets its words as they are
        return ""
    return next((w or "''" for w in words[1:] if not w or '"' in w or w.endswith("\\") and re.search(r"\s", w)), "")


def _typed(a) -> list[list[str]]:
    """The commands an action's copy types, its entry's own line aside."""
    return [] if a.line else a.steps[:1] if a.kind == "apply" else a.steps


def altered_by(a) -> str:
    """:func:`altered`, for what :func:`line_for` gives."""
    return next((w for s in _typed(a) if (w := altered(s, _shell(s)))), "")


def why_not(a) -> str:
    """Why an action is not run from here, whatever the key; '' when it is, after its confirmation."""
    return WHY_NOT.get(policy_of(a), "") if a.kind == "apply" and a.steps else ""


def policy_of(a) -> str:
    """Where an action's command stands in ``RUN_POLICY``: what its entry says (a refused call), else its words."""
    return a.origin or origin_of(a.steps[0], a.cwd)


def line_for(a) -> str:
    """An action's command to copy, one a line: an apply's own alone, never the step that marks its entry done."""
    return a.line or "\n".join(line_of(s, _shell(s)) for s in _typed(a))


def uncopied(text: str) -> str:
    """Why a command is not copied: a character that a terminal acts on, or that no one sees; '' when it can be."""
    return next((c for line in text.split("\n") if (c := termtext.odd(line))), "")


def origin_of(words: list[str], cwd) -> str:
    """Where a command stands in ``RUN_POLICY``, from its first word: what detail.argv would run, and nothing else."""
    if words[:1] == ["brain"]:
        return "brain"
    if words and detail._RUNNABLE_RE.match(words[0]):
        return "installer"
    try:
        detail.script_of(words[0], Path(cwd) if cwd else None)
    except (ValueError, IndexError, OSError):
        return "session"
    return "installer"


def _shell(words: list[str]) -> str:
    return "powershell" if os.name == "nt" or any(w.lower().endswith(".ps1") for w in words[:2]) else "sh"


def quoted(text: str) -> list[str]:
    """The ``brain`` commands a sentence quotes: its backquoted spans, else each « brain ... » up to the first word that
    is prose again (« brain alerts --project demo: every open alert » gives ``brain alerts --project demo``)."""
    text = str(text or "")
    spans = [s for s in _TICKS.findall(text) if detail.split(s)[:1] == ["brain"]]
    if spans:
        return list(dict.fromkeys(spans))
    out = []
    for m in re.finditer(r"(?:^|(?<=[:;(] ))brain (?=[a-z])", text):
        got = _command(text[m.end():])
        if got:
            out.append("brain " + got)
    return list(dict.fromkeys(out))


def _command(rest: str) -> str:
    """The words of ``rest`` that are still the command's: its name, an action, options with their values, ids."""
    words, option = [], False
    for raw in re.findall(r"\"[^\"]*\"|\S+", rest):
        word = raw.rstrip(",;:.)") if not raw.startswith('"') else raw
        plain = re.fullmatch(r"[a-z][a-z-]*", word) is not None
        if not word or not (len(words) < 2 or option or _ARG.match(word) or raw.startswith('"')):
            return " ".join(words[:-1] if len(words) == 2 and re.fullmatch("[a-z]+", words[1]) and plain else words)
        if len(words) == 1 and not (plain or _ARG.match(word)):
            break
        words.append(word)
        option = word.startswith("--") and "=" not in word
        if word != raw:
            break
    return " ".join(words)


def of(d: dict) -> list[Block]:
    """A detail's blocks, in the order to read them: the command its owner alone runs, its other actions, then those its
    sentences quote, each command once."""
    denied = d.get("source") in ("denial", "guard")
    out: list[Block] = []
    order = {"apply": 0, "done": 1}
    for a in sorted((a for a in d.get("actions") or [] if a.steps), key=lambda a: order.get(a.kind, 2)):
        origin = "guard" if denied and a.kind == "apply" else policy_of(a)
        out.append(Block(a.label, line_for(a).split("\n"), str(a.cwd or ""), origin, a.kind, _shell(a.steps[0]),
                         altered_by(a)))
    given = d.get("command")
    if given and not any(b.action == "apply" for b in out):   # a permission's: the owner grants it, nothing applies it
        words = detail.split(given["line"])
        out.insert(0, Block("Command", [given["line"]], given["cwd"], "guard" if denied else origin_of(words, given["cwd"]),
                            "", _shell(words)))
    seen = {line for b in out for line in b.lines}
    for heading, body in d["sections"]:
        for line in (x for text in body if heading in QUOTED_IN for x in quoted(text)):
            if line not in seen:
                seen.add(line)
                out.append(Block(heading, [line]))
    return out


def sections(d: dict, blocks: list[Block]) -> list[tuple[str, list[str]]]:
    """The detail's sections without the one a block replaces (a DDR's Command)."""
    return [s for s in d["sections"] if s[0] != "Command" or not any(b.action == "apply" or b.title == "Command"
                                                                     for b in blocks)]


def heading(b: Block) -> str:
    """A block's title line: what it does, its folder, its shell."""
    return termtext.visible(b.title + (f" · {b.cwd}" if b.cwd else "") + (f" · {b.shell}" if b.shell else ""))


def shown(b: Block) -> list[str]:
    """Its ``$`` lines, to be read on a screen: a character a terminal acts on written as its code."""
    return [f"$ {termtext.visible(line)}" for line in b.lines]


def text_lines(blocks: list[Block]) -> list[str]:
    """The text view: no frame, the folder then ``$`` lines, each whole so that a copy is a command."""
    out = []
    for b in blocks:
        out += ["", "  " + heading(b), *("    " + line for line in shown(b))]
    return ["", "Commands", *out[1:]] if out else []


def as_data(blocks: list[Block]) -> list[dict]:
    return [{**asdict(b), "policy": RUN_POLICY[b.origin]} for b in blocks]
