"""Who acted (wi-brain-agent-attribution; spec-brain-multi-agent-connector § 4.4): the **agent** (claude, cursor,
grok...) and the **client** it ran in (claude-code, cursor-vscode...). Zero token, standard library only.

**The signature**, ``actor``, is ``{agent, client, known_by}``, with the client's ``version`` when it gave one. An
action record carries it (brain.actions.make_ar), and so does each line of the MCP calls ledger below. ``known_by``
says what the name rests on, since a name alone proves nothing:

  hook         the client's own hook recorded the action as it ran
  transcript   read afterwards in the client's transcript
  declared     the client, or who typed the record, said so: an MCP client's ``clientInfo``, ``brain record ar --tool``
               (without ``--tool``, nobody did: the client is ``unknown``)

None is a cryptographic proof: an agent's own key is wi-brain-agent-signing-keys, which adds a value here. A reader
takes a value it does not know as a word, never as a proof. A record without ``actor`` (an older engine's) says its
client in ``session.tool`` only, and its graph node names no agent; :func:`of_record` reads both, for a record
made again (brain.actions.completed). ``session.agent`` is another thing: the subagent's type.

**The calls of the agents whose transcripts the Brain cannot read** are counted: the MCP server writes one line per
tool call in ``<BRAIN_HOME>/ledger/mcp-calls-<yyyy-mm>.jsonl`` (``mcp-call.schema.json``): who, when, which tool, and
whether it failed; never an argument nor an answer. ``brain usage`` sums them by client (:func:`calls`); their cost is
not known. A client is a name it gives itself: folded to ``[a-z0-9-]``, and ``unknown`` when it is an e-mail address,
holds an account id or a secret's shape, or is no name at all (:func:`client_name`).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
from collections import Counter

from . import paths, secretscan

V = 1
LEDGER = "mcp-calls"
UNKNOWN = "unknown"
HOOK, TRANSCRIPT, DECLARED = "hook", "transcript", "declared"
READABLE = "claude-code"   # the one client whose transcripts give its calls and their cost (brain.usage)
# a client whose name does not hold its agent's (brain.msg names a seat's agent from the same table)
AGENTS = {"claude-code": "claude", "claude-desktop": "claude", "cursor": "cursor", "antigravity": "antigravity",
          "codex": "codex", "grok": "grok"}
_FAMILIES = (*dict.fromkeys(AGENTS.values()), "gemini")
_ID = re.compile(r"[0-9a-f]{8}-?(?:[0-9a-f]{4}-?){3}[0-9a-f]{12}", re.I)
_VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,39}")


def client_name(value) -> str:
    """A client's name as an id (``Cursor VSCode``: ``cursor-vscode``); ``unknown`` for none, an e-mail address, an
    account id or what has a secret's shape."""
    if not isinstance(value, str) or "@" in value or _ID.search(value) or secretscan.scan_lines(value):
        return UNKNOWN
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:40].strip("-") or UNKNOWN


def agent_of(client: str) -> str:
    """The agent of a client: the table's, else the family one of its name's words is (``cursor-vscode``: cursor),
    else the client itself."""
    words = client.split("-")
    return AGENTS.get(client) or next((f for f in _FAMILIES if f in words), client)


def of(client, known_by: str, version=None) -> dict:
    """The signature of an action made in ``client``."""
    name = client_name(client)
    out = {"agent": agent_of(name), "client": name, "known_by": known_by}
    if isinstance(version, str) and _VERSION.fullmatch(version) and not _ID.search(version) \
            and not secretscan.scan_lines(version):
        out["version"] = version
    return out


def of_record(ar: dict) -> dict:
    """An action record's signature; an older engine's record, which has none, reads from its session's tool."""
    own = ar.get("actor")
    if isinstance(own, dict) and own.get("agent") and own.get("client"):
        return own
    return of((ar.get("session") or {}).get("tool"), known_by(ar.get("source")))


def known_by(source) -> str:
    """What an action record's ``source`` makes of its client's name."""
    return source if source in (HOOK, TRANSCRIPT) else DECLARED


# --- the MCP calls ledger ---------------------------------------------------------------------------------------------

def record_call(client: dict, tool: str, kind: str, failed: bool) -> None:
    """One line for a tool call, unless ``BRAIN_CAPTURE=0`` (the owner's switch, as for the hooks and the guards'
    ledger); the ledger's folder made when missing (a container's is new). Never raises: a count never costs a client
    its answer."""
    if os.environ.get("BRAIN_CAPTURE", "1") == "0":
        return
    try:
        from . import faults, timing, transcript

        at = transcript.iso(faults.now())
        timing.append(paths.ledger_dir() / f"{LEDGER}-{at[:7]}.jsonl",
                      {"v": V, "at": at, "actor": of(client.get("name"), DECLARED, client.get("version")),
                       "tool": tool, "kind": kind, "failed": bool(failed)})
    except Exception as exc:  # noqa: BLE001
        with contextlib.suppress(Exception):   # a closed stderr
            print(f"brain mcp: a call was not counted ({type(exc).__name__})", file=sys.stderr)


def read_calls(since: str = "", until: str = "") -> list[dict]:
    """The ledger's lines of the days in [since, until) ('' : open); a line that is not one, or of a higher ``v``, is
    skipped."""
    out = []
    for f in sorted(paths.ledger_dir().glob(f"{LEDGER}-*.jsonl")):
        month = f.stem[len(LEDGER) + 1:]
        if (since and month < since[:7]) or (until and month > until[:7]):
            continue
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").split("\n")
        except OSError:
            continue
        for line in lines:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not isinstance(r, dict) or r.get("v") != V or not isinstance(r.get("actor"), dict):
                continue
            day = str(r.get("at") or "")[:10]
            if day and (not since or day >= since) and (not until or day < until):
                out.append(r)
    return out


def calls(since: str = "", until: str = "") -> list[dict]:
    """The calls by agent and client, the most first: ``{agent, client, calls, writes, failed, in_transcripts}``;
    ``in_transcripts``: brain usage counts them, with their cost, in that client's sessions too."""
    groups: dict[tuple[str, str], Counter] = {}
    for r in read_calls(since, until):
        who = r["actor"]
        g = groups.setdefault((str(who.get("agent") or UNKNOWN), str(who.get("client") or UNKNOWN)), Counter())
        g.update(calls=1, writes=r.get("kind") == "write", failed=bool(r.get("failed")))
    return sorted(({"agent": a, "client": c, "calls": g["calls"], "writes": g["writes"], "failed": g["failed"],
                    "in_transcripts": c == READABLE} for (a, c), g in groups.items()),
                  key=lambda r: (-r["calls"], r["client"]))


def calls_line(rows: list[dict], limit: int = 5) -> str:
    """``cursor 12 (cursor-vscode, 2 writes), grok 3``: the calls no transcript gives; '' for none."""
    rows = [r for r in rows if not r["in_transcripts"]]
    shown = []
    for r in rows[:limit]:
        notes = ([r["client"]] if r["client"] != r["agent"] else []) + \
            [f"{r[k]} {word}" for k, word in (("writes", "to write"), ("failed", "failed")) if r[k]]
        shown.append(f"{r['agent']} {r['calls']}" + (f" ({', '.join(notes)})" if notes else ""))
    return ", ".join(shown) + (f" and {len(rows) - limit} more" if len(rows) > limit else "")
