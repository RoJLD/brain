"""The token ledger (wi-brain-token-ledger; spec 2026-11-02 learned harness §3.5 and §3.16): what every session cost,
read from Claude Code's transcripts at zero token, standard library only.

Each main transcript (``~/.claude/projects/<folder>/<session>.jsonl``) and its subagents' are scanned once into one
row of ``$BRAIN_HOME/usage/sessions.json``, scanned again only when a file changed (its size, its time, its subagents).
The ledger keeps a row when Claude Code deletes the transcript (``cleanupPeriodDays``): it is the history. A row holds
metadata only: tokens, models, costs, times, tool names, the program and subcommand of a shell command (never its
arguments), item ids, hashes of the briefs; every row is secret-scanned before it is written.

Per session, from every API message (one per message id, as ``brain.transcript`` counts them):

  tokens      input, output (thinking included), cache read, cache write (1 h and 5 min), the main transcript's and
              the subagents' apart, by model, by UTC day and by UTC hour (the hours: what brain.quota converts into
              a share of the plan's quota windows);
  cost        the API-equivalent price in USD (``PRICES``: the price list of the claude-api reference, 2026-10-06,
              which reproduces Claude Code's own ``totalCostUSD``; fast mode at twice the price), whatever the plan;
              the plan (``PLANS``, config.json ``usage.plans``: Ultra since 2026-11-02, Pro before) is a label;
  phase       each message by the tool calls it makes, the strongest first: merge (git merge, rebase, pull,
              cherry-pick, gh pr merge), review (review skills and agents, gh pr view|diff|checks, git diff), test
              (pytest, linters, brain check), build (Edit, Write, sed -i, a redirect into a file), ship (commit, push,
              gh pr create, the brain record commands, the plan tools), wait (questions to the owner), explore
              (the rest: reads, searches, other commands); a message with no tool call keeps the phase before it;
              the cache written again by a message whose context is mostly rewritten (cache expired after a wait,
              a compaction) goes to ``reload``; each phase's cost, messages and active time;
  tool        each tool's calls, cost (a message's cost shared among its calls), result size and failures; each shell
              command's program and subcommand the same; each skill's calls and the cost of the turn it drove;
  sequences   the 3-step runs of tool calls and commands (``git add > git commit > git push``), counted with their
              cost: a run repeated across sessions is a script candidate;
  signals     token-free reasons for a cost: prompts, compactions, context reloads, review rounds (runs of review
              messages), merge commands and conflicts, failing command streaks (thrash: failures with no edit in
              between), files edited, the plan's steps at its first and last version, questions to the owner and
              the time waiting on a message, the first ``START_MESSAGES`` messages' cost (the cost of a resume);
  agents      the subagents' and the workflow agents' transcripts (``<session>/subagents/agent-<id>.jsonl``, and
              ``<session>/subagents/workflows/<run>/agent-<id>.jsonl``) read with the session that launched them: their
              tokens and cost are in its ``cost`` and its hours (what brain.quota and the governor read), not in its
              ``main_cost``; ``agents`` says whose they are: the plain subagents by label (the ``description`` of
              their ``.meta.json``), each workflow run by its id with its agents' count, days, phases and labels (the
              meta's, else the run's ``journal.jsonl``). A message a subagent's transcript holds is counted once, as
              the subagent's, should the parent's transcript carry a copy of it;
  brief       from the first prompt: a sub-session (started by another session), its task class and context budget
              (the owner's sub-session rule), the item ids it names, its size; the hash that links it to the
              session that started it (``start_session``).

``brain usage`` reads the ledger back (brain.cost joins it to the backlog: items, themes, milestones).
"""

from __future__ import annotations

import hashlib
import json
import re
import statistics
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import faults, paths, prices, secretscan, spend, stateio, toolids, transcript
from .usage_shell import _BUILD_TOOLS, _MERGE_RE, _SHIP_TOOLS, _WAIT_TOOLS, SHELL_TOOLS, commands, phase_of

# the price list (brain.prices), read as usage.X by the other modules
PRICES, LONG_PROMPT, FAMILIES, FAST = prices.PRICES, prices.LONG_PROMPT, prices.FAMILIES, prices.FAST
_price_table, cost_parts, message_cost = prices._price_table, prices.cost_parts, prices.message_cost
token_rates, tokens_cost = prices.token_rates, prices.tokens_cost

SCAN_V = 6  # a row scanned by an older scanner is scanned again while its transcript exists (2: the hours; 3: the
#            subagents and workflow runs apart, ``agents``; 4: the usage counters by tool id, ``tooling``, ``refused``;
#            5: the context buckets, the hand-over simulation, the outputs' downstream cost and the base, ``spend``;
#            6: each agent's role and model, ``agents``)
START_MESSAGES = 10
REFUSED_KEEP = 200  # a session's refused tool calls kept by tool use id, for the guards ledger's join
HOOK_FAILS = ("hook_cancelled", "hook_blocking_error", "hook_non_blocking_error", "hook_error_during_execution")
RELOAD_MIN = 20_000  # a context below this is not a reload
NGRAM = 3
NGRAM_KEEP = 60  # per session
PHASES = ("explore", "build", "test", "review", "ship", "merge", "wait", "reload")

PLANS = (("2026-11-02", "Ultra"), ("", "Pro"))  # (since, plan), newest first; config.json usage.plans overrides

_ID_RE = re.compile(r"\b(?:wi|ms|spec)-[a-z0-9]+(?:-[a-z0-9]+)*\b")
_CLOSE_RE = re.compile(r"\bbrain\s+item\s+close\s+((?:wi|ms|spec)-[a-z0-9-]+)")
_CLASS_RE = re.compile(r"task class\W{0,8}(trivial|standard|strategic)", re.I)
_BUDGET_RE = transcript._BUDGET_RE
_SIDE = "Background (from the session that started this one)"
_CMD_RE = re.compile(r"<command-name>/?([\w:.-]+)</command-name>")
_NO_STEP = _SHIP_TOOLS | {"ToolSearch"}  # bookkeeping between the steps of a sequence, not a step


def plan_of(day: str, plans=None) -> str:
    """The plan in force on ``day`` (YYYY-MM-DD)."""
    for since, name in sorted(plans or PLANS, key=lambda p: p[0], reverse=True):
        if day >= since:
            return name
    return ""


def plans_from(cfg_usage: dict | None) -> tuple:
    rows = (cfg_usage or {}).get("plans") or []
    return tuple((str(r.get("since") or ""), str(r.get("plan") or "")) for r in rows) or PLANS


def _short(name: str) -> str:
    return name.rsplit("__", 1)[-1] if name.startswith("mcp__") else name


def _norm(text: str) -> str:
    return " ".join(str(text or "").split())


def brief_key(text: str) -> str:
    """The hash that links a sub-session's first prompt to the start_session call that wrote it: the first 200
    characters of the task (after ``Task:`` in a sub-session's prompt), whitespace collapsed."""
    t = str(text or "")
    if _SIDE in t and "\nTask:" in t:
        t = t.split("\nTask:", 1)[1]
    return hashlib.sha1(_norm(t)[:200].encode("utf-8")).hexdigest()[:16]


# One preamble segment at the start of a task: the ultracode keyword, or a task class or budget up to its punctuation
_PREAMBLE_RE = re.compile(r"^\s*(?:ultracode\b|(?:task class|context budget|master budget|budget)\b[^.,;:\n]*"
                          r"(?::[^.,;\n]*)?)[ \t]*[.,;:]?\s*", re.IGNORECASE)


def task_item(text: str) -> str:
    """The item a session's task is about: the first ``wi-``/``ms-``/``spec-`` id of the first paragraph of the task
    proper, as a lot's « You are the lot for wi-x »; '' when that paragraph names none, as a hand-over's « you are the
    successor coordinator, taking over from … ». The task starts after ``Task:`` in a sub-session's prompt (the
    background is skipped); only the preamble's words are taken off its start (``ultracode``, « Task class … »,
    « Context budget … », « budget 400k », each up to its punctuation), never a whole line, and a paragraph made of
    nothing else is skipped. Only the first paragraph left is read: never an id of a later paragraph (the subgraph's
    neighbours, the items in flight), nor a glob (``wi-x-*``); wi-brain-brief-self-coordinator."""
    t = str(text or "")
    if _SIDE in t and "\nTask:" in t:
        t = t.split("\nTask:", 1)[1]
    for para in re.split(r"\n[ \t]*\n", t):
        while (m := _PREAMBLE_RE.match(para)) and m.end():
            para = para[m.end():]
        if para.strip():
            return next((m.group(0) for m in _ID_RE.finditer(para) if not para[m.end():].startswith(("*", "-*"))),
                        "")
    return ""


def first_prompt(path: str | Path) -> str:
    """The first prompt of a main transcript, read as :class:`Scan` reads one (a user record's text, neither a tool
    result nor an injected record) and only up to it; '' without one or when the file cannot be read."""
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict) or rec.get("type") != "user" or rec.get("isMeta"):
                    continue
                content = (rec.get("message") or {}).get("content")
                blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
                if any(b.get("type") == "tool_result" for b in blocks):
                    continue
                text = content if isinstance(content, str) else "\n".join(
                    str(b.get("text") or "") for b in blocks if b.get("type") == "text")
                if text.strip():
                    return text
    except OSError:
        return ""
    return ""


def kind_of(*texts: str) -> str:
    """The kind of work a session's title, branch and brief say: spec, review, fix or build."""
    t = " ".join(texts).lower()
    if re.search(r"brainstorm|\bspec\b|specs/", t):
        return "spec"
    if re.search(r"\breview\b", t):
        return "review"
    if re.search(r"\bfix\b|\bbug\b|\bhotfix\b", t):
        return "fix"
    return "build"


def _day(ts: str) -> str:
    return ts[:10] if ts else ""


def _hour(ts: str) -> str:
    """``2026-11-02T21``: a UTC hour's bucket."""
    return ts[:13] if len(ts) >= 13 else ""


def _secs(a: str, b: str) -> float:
    x, y = transcript.parse_ts(a), transcript.parse_ts(b)
    return (y - x).total_seconds() if x and y else 0.0


def _bucket() -> dict:
    return {"cost": 0.0, "messages": 0, "output": 0, "active_s": 0.0}


def _add_to(d: dict, key: str, **vals) -> None:
    row = d.setdefault(key, {})
    for k, v in vals.items():
        row[k] = row.get(k, 0) + v


# --- the scan ---

class Scan:
    """One transcript's records into a ledger row; a subagent's transcript is scanned apart and merged."""

    def __init__(self, prices: dict | None = None, skip: set | None = None) -> None:
        self.prices = prices
        self.skip = skip or set()  # the message ids a subagent's transcript holds: its, not this one's
        self.st = transcript.SessionStats()
        self.cost = 0.0
        self.unpriced = 0
        self.by_model: dict[str, dict] = {}
        self.days: dict[str, dict] = {}
        self.hours: dict[str, dict] = {}
        self.phases: dict[str, dict] = {}
        self.tools: dict[str, dict] = {}
        self.cmds: dict[str, dict] = {}
        self.skills: dict[str, dict] = {}
        self.ngrams: dict[str, list] = {}
        self.window: list[tuple[str, float]] = []
        self.sig = Counter()
        self.start = {"messages": 0, "cost": 0.0, "cache_read": 0, "cache_write": 0, "tool_calls": 0}
        self.uses: dict[str, tuple] = {}
        self.msg: dict | None = None
        self.seen: set[str] = set()
        self.last_ts = ""
        self.phase = "explore"
        self.prev_phase = ""
        self.skill_turn = ""
        self.first_prompt = ""
        self.spawned: list[str] = []
        self.closed: list[str] = []
        self.plan_steps: list[int] = []
        self.edited: set[str] = set()
        self.streak = 0
        self.max_streak = 0
        self.wait_s = 0.0
        self.tooling: dict[str, dict[str, dict]] = {}   # {kind: {tool id: counters}} (wi-brain-rule-usage)
        self.fired: dict[str, set] = {}   # {hook id: the runs (tool use or turn ids) it fired on}
        self.last_hook: dict[str, str] = {}   # {hook event: the hook id that fired last}
        self.refused: dict[str, str] = {}   # {tool use id: the guard that refused it}
        self.tool_skill = ""
        self.cwd = ""
        self.spend = spend.Spend()   # --by context and --by output (wi-brain-cache-report)

    # --- records ---
    def feed_file(self, path: str | Path) -> None:
        for rec, _ in transcript.iter_records(path):
            self.feed(rec)
        self._flush()

    def feed(self, rec: dict) -> None:
        t, ts = rec.get("type"), rec.get("timestamp") or ""
        if t == "assistant" and self.skip and (rec.get("message") or {}).get("id") in self.skip:
            return  # a subagent's message copied into its parent's transcript: counted once, as the subagent's
        self.st.feed(rec)
        self._where(rec)
        if t == "assistant":
            self._assistant(rec, ts)
        elif t == "user":
            self._flush()
            self._user(rec, ts)
        elif t in ("system", "attachment"):
            self._meta(rec, ts)
        if ts and t in ("user", "assistant", "attachment", "system"):
            if self.last_ts:
                gap = _secs(self.last_ts, ts)
                if 0 < gap <= transcript.GAP_S:
                    _add_to(self.phases, self.phase, active_s=gap)
            if ts > self.last_ts:
                self.last_ts = ts

    def _assistant(self, rec: dict, ts: str) -> None:
        msg = rec.get("message") or {}
        mid, model = msg.get("id") or "", msg.get("model") or ""
        if self.msg and self.msg["id"] != mid:
            self._flush()
        if not self.msg:
            self.msg = self._opened(msg, mid, model, ts)
        self.msg["uses"] += [b for b in msg.get("content") or [] if isinstance(b, dict) and b.get("type") == "tool_use"]
        self._cited(msg.get("content"))

    def _opened(self, msg: dict, mid: str, model: str, ts: str) -> dict:
        """A new API message, priced once per message id (a synthetic one and one seen before cost nothing)."""
        opened = {"id": mid, "ts": ts, "uses": [], "cost": 0.0, "part": {}, "model": model}
        if not mid or model == "<synthetic>" or mid in self.seen:
            return opened
        self.seen.add(mid)
        part = transcript._usage_tokens(msg.get("usage") or {})
        speed = (msg.get("usage") or {}).get("speed") or ""
        parts = cost_parts(part, model, speed, self.prices)
        usd = None if parts is None else sum(parts.values())
        if usd is None:
            self.unpriced += 1
            usd = 0.0
        opened.update(cost=usd, part=part, parts=parts, rates=token_rates(part, model, speed, self.prices))
        return opened

    def _cited(self, content) -> None:
        """The Rule nodes the model's text cites."""
        for b in content if isinstance(content, list) else []:
            for rid in toolids.rule_ids(b.get("text")) if isinstance(b, dict) and b.get("type") == "text" else []:
                self._count("rule", rid, cited=1)

    def _flush(self) -> None:
        m, self.msg = self.msg, None
        if not m:
            return
        uses, usd, part, ts = m["uses"], m["cost"], m["part"], m["ts"]
        phase = phase_of(uses) or self.phase
        if part:
            self._priced(m, phase)
        if phase == "review" and self.prev_phase != "review":
            self.sig["review_rounds"] += 1
        self.prev_phase = self.phase = phase
        share = usd / len(uses) if uses else usd
        if not uses and part:
            _add_to(self.tools, "(text)", calls=0, cost=usd)
        for u in uses:
            self._use(u, share, ts)

    def _priced(self, m: dict, phase: str) -> None:
        """A priced message's tokens and cost: by model, UTC day and hour, phase (a context reload apart), the
        session's start, the skill driving the turn."""
        usd, part, ts, model = m["cost"], m["part"], m["ts"], m["model"]
        n = self.sig["messages"]
        self.sig["messages"] += 1
        self.cost += usd
        row = self.by_model.setdefault(model, {k: 0 for k in transcript.TOKEN_KEYS} | {"cost": 0.0})
        for k in transcript.TOKEN_KEYS:
            row[k] += part.get(k, 0)
        row["cost"] += usd
        total = part["input"] + part["output"] + part["cache_read"] + part["cache_write"]
        _add_to(self.days, _day(ts), cost=usd, messages=1, output=part["output"], tokens=total)
        _add_to(self.hours, _hour(ts), cost=usd, messages=1, tokens=total)
        self.spend.message(part, usd, m.get("parts"), m.get("rates") or (0.0, 0.0))
        reload_usd = self._reload(part, model) if n else 0.0
        _add_to(self.phases, phase, cost=usd - reload_usd, messages=1, output=part["output"])
        if n < START_MESSAGES:
            self._started(part, usd, len(m["uses"]))
        if self.skill_turn:
            _add_to(self.skills, self.skill_turn, cost=usd)
        if self.tool_skill:
            self._count("skill", self.tool_skill, calls=0, cost=usd)

    def _reload(self, part: dict, model: str) -> float:
        """The cost of a context written again (mostly rewritten: the cache expired after a wait, a compaction), 0
        for any other message."""
        ctx = part["input"] + part["cache_read"] + part["cache_write"]
        if ctx <= RELOAD_MIN or part["cache_write"] <= 0.5 * ctx:
            return 0.0
        reload_usd = message_cost({"cache_write": part["cache_write"], "cache_write_1h": part["cache_write_1h"],
                                   "cache_write_5m": part["cache_write_5m"]}, model, prices=self.prices) or 0.0
        self.sig["reloads"] += 1
        self.sig["reload_tokens"] += part["cache_write"]
        _add_to(self.phases, "reload", cost=reload_usd)
        return reload_usd

    def _started(self, part: dict, usd: float, calls: int) -> None:
        """One of the session's first START_MESSAGES messages: the cost of a resume."""
        self.start["messages"] += 1
        self.start["cost"] += usd
        self.start["cache_read"] += part["cache_read"]
        self.start["cache_write"] += part["cache_write"]
        self.start["tool_calls"] += calls

    def _use(self, u: dict, share: float, ts: str) -> None:
        name, inp = u.get("name") or "?", u.get("input") or {}
        _add_to(self.tools, name, calls=1, cost=share)
        self.sig["tool_calls"] += 1
        counted = self._tooling_of(name, inp, share)
        if name in SHELL_TOOLS:
            keys = steps = self._shell(str(inp.get("command") or ""), share)
        else:
            keys, steps = [], [] if name in _NO_STEP else [_short(name)]
            self._tool(name, inp)
        for s in steps:
            self._step(s, share / max(len(steps), 1))
        if u.get("id"):
            self.uses[u["id"]] = (name, keys, ts, counted)

    def _shell(self, cmd: str, share: float) -> list[str]:
        """A shell command's programs (each with its share of the call's cost), the items it closes, its merges and
        rebases; its programs, the call's steps."""
        keys = commands(cmd)
        for k in keys:
            _add_to(self.cmds, k, calls=1, cost=share / len(keys))
        for item in _CLOSE_RE.findall(cmd):
            if item not in self.closed:
                self.closed.append(item)
        if _MERGE_RE.search(cmd):
            self.sig["merges"] += 1
        if re.search(r"\bgit\s+(?:-C\s+\S+\s+)?rebase\b", cmd):
            self.sig["rebases"] += 1
        return keys

    def _tool(self, name: str, inp: dict) -> None:
        """What another tool's call tells: a file edited, the skill driving the turn, the plan's steps, a sub-session
        started, a question to the owner, a turn ended blocked on the owner."""
        if name in _BUILD_TOOLS:
            fp = inp.get("file_path") or inp.get("notebook_path")
            if fp:
                self.edited.add(str(fp))
            self.streak = 0
        elif name == "Skill" and inp.get("skill"):
            self.skill_turn = str(inp["skill"])
            _add_to(self.skills, self.skill_turn, calls=1)
            self.tool_skill = toolids.slash_skill(self.skill_turn)
        elif name == "mcp__ccd_turn__update_plan" and isinstance(inp.get("items"), list):
            self.plan_steps.append(len(inp["items"]))
        elif name == "mcp__ccd_session__start_session" and inp.get("prompt"):
            self.spawned.append(brief_key(inp["prompt"]))
        elif name in _WAIT_TOOLS:
            self.sig["asks"] += 1
        elif name == "mcp__ccd_turn__wrap_up" and inp.get("blocked"):
            self.sig["blocked"] += 1

    # --- the usage counters by tool id (wi-brain-rule-usage) ---
    def _count(self, kind: str, tid: str, **vals) -> None:
        if tid:
            _add_to(self.tooling.setdefault(kind, {}), tid, **({"calls": 1} | vals))

    def _uses_of(self, name: str, inp: dict) -> list[tuple[str, str, str]]:
        """(kind, tool id, form) of the tools a call uses besides itself (its own name is in ``tools``): a skill (a
        Skill call, a Read of its SKILL.md, an Agent's prompt naming it), an instruction file read, a brain command."""
        if name == "Skill" and inp.get("skill"):
            return [("skill", toolids.slash_skill(str(inp["skill"])), "call")]
        if name == "Read":
            path = str(inp.get("file_path") or "")
            if toolids.skill_of_path(path):
                return [("skill", toolids.skill_of_path(path), "read")]
            return ([("rule", toolids.rule_file(path, toolids.project_root(self.cwd)), "read")]
                    if toolids.is_rule_file(path) else [])
        if name in ("Agent", "Task"):
            return [("skill", sid, "agent") for sid in toolids.skills_in(inp.get("prompt"))]
        if name in SHELL_TOOLS:
            return [("command", w, "") for w in toolids.brain_units(str(inp.get("command") or ""))]
        return []

    def _tooling_of(self, name: str, inp: dict, share: float) -> list[tuple[str, str]]:
        """Count the tools a call uses (:meth:`_uses_of`), each with its share of the call's cost, and the rules it
        cites; their (kind, id), for its result."""
        out = [o for o in self._uses_of(name, inp) if o[1]]
        for kind, tid, via in out:
            self._count(kind, tid, cost=share / len(out), **({via: 1} if via else {}))
        cited = str(inp.get("command") or "") if name in SHELL_TOOLS else json.dumps(inp, ensure_ascii=False)
        for rid in toolids.rule_ids(cited):
            self._count("rule", rid, cited=1)
        return [(k, t) for k, t, _ in out]

    def _result_tooling(self, counted: list[tuple[str, str]], text: str, b: dict) -> None:
        """A result's size and failure to the tools its call used; a guard's refusal to its guard."""
        for kind, tid in counted:
            _add_to(self.tooling[kind], tid, chars=len(text), fails=1 if b.get("is_error") else 0)
        guard = toolids.refusal_guard(text) if b.get("is_error") else ""
        if guard:
            self.refused[str(b.get("tool_use_id") or f"?{len(self.refused)}")] = guard
            self._count("guard", guard)

    def _hook(self, hid: str, run: str, **vals) -> None:
        if not hid:
            return
        self.fired.setdefault(hid, set()).add(run)
        _add_to(self.tooling.setdefault("hook", {}), hid, **vals)
        self.last_hook[hid.split(":", 1)[0]] = hid

    def _where(self, rec: dict) -> None:
        """The session's folder; an instruction file's id is relative to its project's root
        (:func:`brain.toolids.project_root`), so a cd within the project keeps the ids."""
        self.cwd = str(rec.get("cwd") or self.cwd)

    def _meta(self, rec: dict, ts: str) -> None:
        """A system record (a compaction, the Stop hooks' summary) or an attachment (a hook's run, an instruction
        file loaded)."""
        if rec.get("type") == "system":
            self._system(rec, ts)
            return
        a = rec.get("attachment")
        kind = str(a.get("type") or "") if isinstance(a, dict) else ""
        self.spend.attachment(a, kind, pending=self.msg is not None)
        if kind.startswith("hook_"):
            self._hook_attachment(a, kind, ts)
        elif kind in ("instructions", "nested_memory"):
            for path, text in _loaded(a):
                self._count("rule", toolids.rule_file(path, toolids.project_root(self.cwd)), loaded=1,
                            chars=len(text))

    def _system(self, rec: dict, ts: str) -> None:
        if rec.get("subtype") == "compact_boundary":
            self._flush()
            self.spend.compaction()
        elif rec.get("subtype") == "stop_hook_summary":
            self._hook("Stop", str(rec.get("toolUseID") or ts), runs=int(rec.get("hookCount") or 0),
                       fails=1 if rec.get("hookErrors") else 0)

    def _hook_attachment(self, a: dict, kind: str, ts: str) -> None:
        """A hook's run (its output, its cancellation, its error) or the context a hook injects (counted to the hook
        of its event that ran last when it names only the event)."""
        if kind == "hook_additional_context":
            name = str(a.get("hookName") or "")
            hid = toolids.hook_id(name) if ":" in name else self.last_hook.get(name) or toolids.hook_id(name)
            chars = sum(len(c) for c in a.get("content") or [] if isinstance(c, str))
            if hid:
                _add_to(self.tooling.setdefault("hook", {}), hid, chars=chars)
        elif a.get("hookName"):
            failed = kind in HOOK_FAILS or a.get("exitCode") not in (0, None)
            self._hook(toolids.hook_id(str(a["hookName"])), str(a.get("toolUseID") or ts), runs=1,
                       ms=_ms(a.get("durationMs")), fails=int(failed), timeouts=int(bool(a.get("timedOut"))))

    def _step(self, step: str, usd: float) -> None:
        self.window = (self.window + [(step, usd)])[-NGRAM:]
        if len(self.window) == NGRAM and len({s for s, _ in self.window}) > 1:
            key = " > ".join(s for s, _ in self.window)
            row = self.ngrams.setdefault(key, [0, 0.0])
            row[0] += 1
            row[1] += sum(c for _, c in self.window)

    def _user(self, rec: dict, ts: str) -> None:
        content = (rec.get("message") or {}).get("content")
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        results = [b for b in blocks if b.get("type") == "tool_result"]
        if results:
            for b in results:
                self._result(b, ts)
            return
        text = content if isinstance(content, str) else "\n".join(b.get("text", "") for b in blocks
                                                                  if b.get("type") == "text")
        self.spend.output("injected" if rec.get("isMeta") else "prompt", len(text))
        if not rec.get("isMeta") and text.strip():
            self._prompt(text, ts)

    def _prompt(self, text: str, ts: str) -> None:
        """The owner's prompt: the time waited on it, the slash command (skill) that drives the turn, the first one
        (the brief)."""
        self.sig["prompts"] += 1
        if self.last_ts:
            self.wait_s += max(0.0, _secs(self.last_ts, ts))
        m = _CMD_RE.search(text)
        self.skill_turn = m.group(1) if m else ""
        self.tool_skill = toolids.slash_skill(self.skill_turn)
        if self.skill_turn:
            _add_to(self.skills, self.skill_turn, calls=1)
        if self.tool_skill:
            self._count("skill", self.tool_skill, slash=1)
        if not self.first_prompt:
            self.first_prompt = text

    def _result(self, b: dict, ts: str) -> None:
        name, keys, at, counted = self.uses.pop(b.get("tool_use_id") or "", ("?", [], "", []))
        c = b.get("content")
        text = c if isinstance(c, str) else "\n".join(x.get("text", "") for x in c if isinstance(x, dict)) \
            if isinstance(c, list) else ""
        _add_to(self.tools, name, result_chars=len(text))
        self.spend.result(name, keys, c, text)
        self._result_tooling(counted, text, b)
        if name in _WAIT_TOOLS and at:
            self.sig["ask_wait_s"] += int(max(0.0, _secs(at, ts)))
        if name not in SHELL_TOOLS:
            return
        if b.get("is_error"):
            _add_to(self.tools, name, fails=1)
            for k in keys:
                _add_to(self.cmds, k, fails=1)
            self.streak += 1
            self.max_streak = max(self.max_streak, self.streak)
            if self.streak == 3:
                self.sig["thrash"] += 1
        else:
            self.streak = 0
        if "CONFLICT" in text and any(k.startswith("git") for k in keys):
            self.sig["conflicts"] += 1

    # --- merge and row ---
    def merge(self, sub: "Scan") -> None:
        """A subagent's scan into its session's."""
        self.cost += sub.cost
        self.unpriced += sub.unpriced
        for src, dst in ((sub.by_model, self.by_model), (sub.days, self.days), (sub.hours, self.hours),
                         (sub.phases, self.phases),
                         (sub.tools, self.tools), (sub.cmds, self.cmds), (sub.skills, self.skills)):
            for k, vals in src.items():
                _add_to(dst, k, **vals)
        for k, (n, usd) in sub.ngrams.items():
            row = self.ngrams.setdefault(k, [0, 0.0])
            row[0] += n
            row[1] += usd
        for k in ("reloads", "reload_tokens", "review_rounds", "merges", "rebases", "conflicts", "thrash",
                  "tool_calls"):
            self.sig[k] += sub.sig[k]
        for kind, tools in sub.tooling.items():
            for k, vals in tools.items():
                _add_to(self.tooling.setdefault(kind, {}), k, **vals)
        for k, runs in sub.fired.items():
            self.fired.setdefault(k, set()).update(runs)
        self.refused.update(sub.refused)
        self.edited |= sub.edited
        self.max_streak = max(self.max_streak, sub.max_streak)

    def row(self, path: Path, sig: list, subs: list[tuple[dict, "Scan"]]) -> dict:
        st = self.st
        first = self.first_prompt
        title = st.title or ""
        branch = _most(st.branches)
        main_cost = self.cost - sum(s.cost for _, s in subs)
        sub_types: dict[str, dict] = {}
        for info, s in subs:
            _add_to(sub_types, info.get("type") or "?", count=1, cost=s.cost)
        top = sorted(self.ngrams.items(), key=lambda kv: (-kv[1][0], kv[0]))[:NGRAM_KEEP]
        row = {
            "v": SCAN_V, "sig": sig,
            "session_id": st.session_id or path.stem, "transcript": paths.relative_transcript(path),
            "title": title, "folder": _most(st.folders), "branch": branch,
            "start": st.first_ts, "end": st.last_ts, "active_s": int(st.active_s),
            "model": _most(st.models), "effort": _most(st.efforts),
            "brief": brief_of(first, st.budget),
            "spawned": list(dict.fromkeys(self.spawned)), "closed": self.closed,
            "title_items": list(dict.fromkeys(_ID_RE.findall(title))), "items": list(st.items),
            "prs": [f"{p['repo']}#{p['number']}" for p in st.prs.values()],
            "kind": kind_of(title, branch, first[:400]),
            "cost": round(self.cost, 4), "main_cost": round(main_cost, 4), "unpriced": self.unpriced,
            "tokens": {k: st.tokens.get(k, 0) for k in transcript.TOKEN_KEYS},
            "sub_tokens": _sum_tokens(s.st for _, s in subs), "subagents": _rounded(sub_types),
            "agents": agents_of(subs),
            "by_model": _rounded(self.by_model), "days": _rounded(self.days), "hours": _rounded(self.hours),
            "phases": _rounded(self.phases),
            "tools": _rounded(self.tools), "commands": _rounded(self.cmds), "skills": _rounded(self.skills),
            "tooling": tooling_rounded(self.tooling, self.fired),
            "refused": dict(list(self.refused.items())[:REFUSED_KEEP]),
            "ngrams": {k: [n, round(c, 4)] for k, (n, c) in top},
            "context": {"peak": st.ctx_peak, "compactions": st.compactions},
            "start_cost": {k: round(v, 4) if isinstance(v, float) else v for k, v in self.start.items()},
            "signals": self._signals(),
            "spend": spend.row_of(self.spend, [s.spend for _, s in subs]),
        }
        cleaned, _ = secretscan.clean(row)
        return cleaned

    def _signals(self) -> dict:
        st, steps = self.st, self.plan_steps
        signals = dict(self.sig)
        signals.update(compactions=st.compactions, files_edited=len(self.edited), max_fail_streak=self.max_streak,
                       wait_s=int(self.wait_s), plan_first=steps[0] if steps else 0,
                       plan_last=steps[-1] if steps else 0, plan_versions=len(steps), api_errors=st.api_errors)
        return signals


def _most(counter: Counter) -> str:
    """A counter's most common key, '' when it is empty."""
    return counter.most_common(1)[0][0] if counter else ""


def brief_of(first: str, budget: int) -> dict:
    """What a session's first prompt says of it: a sub-session's (started by another session), the hash that links it
    to its start_session call, its task class, its context budget (``budget``, the transcript's, when the prompt names
    none), the item ids it names, its size."""
    m_class, m_budget = _CLASS_RE.search(first), _BUDGET_RE.search(first)
    if m_budget:
        budget = int(float(m_budget.group(1).replace(",", ".")) * (1e3 if m_budget.group(2).lower() == "k" else 1e6))
    return {"side": _SIDE in first, "key": brief_key(first) if first else "",
            "class": m_class.group(1).lower() if m_class else "", "budget": budget,
            "items": list(dict.fromkeys(_ID_RE.findall(first)))[:20], "chars": len(first)}


def _ms(v) -> float:
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _loaded(a: dict) -> list[tuple[str, str]]:
    """(path, text) of the instruction files an ``instructions`` or ``nested_memory`` attachment loads."""
    if a.get("type") == "nested_memory":
        c = a.get("content")
        text = c.get("content") if isinstance(c, dict) else c
        return [(str(a["path"]), str(text or ""))] if a.get("path") else []
    return [(str(f["path"]), str(f.get("content") or "")) for f in a.get("files") or []
            if isinstance(f, dict) and f.get("path")]


def tooling_rounded(t: dict, fired: dict) -> dict:
    """The usage counters of a row: a hook's ``calls`` are the runs it fired on (the commands of one matcher that
    answer one tool call are one call: the export's unit)."""
    out = {}
    for kind, tools in t.items():
        rows = _rounded(tools)
        if kind == "hook":
            for k, v in rows.items():
                v["calls"] = len(fired.get(k) or ())
        out[kind] = rows
    return out


def _rounded(d: dict) -> dict:
    return {k: {kk: round(vv, 4) if isinstance(vv, float) else _rounded(vv) if kk == "roles" else vv
                for kk, vv in v.items()} for k, v in d.items()}


NO_LABEL = "(no label)"
UNKNOWN_MODEL = "?"  # an agent with no priced message and no model in its meta


def role_of(info: dict) -> str:
    """An agent's role (wi-brain-review-model-routing): a workflow agent's label before its colon (``verify:x#0``:
    verify), else its phase; a plain subagent's type (Explore, general-purpose); ``-`` when nothing says it."""
    label = str(info.get("label") or "")
    if info.get("run"):
        return (label.split(":", 1)[0].strip().lower() if ":" in label else "") or str(info.get("phase") or "-").lower()
    return str(info.get("type") or "-")


def _model_of(s: "Scan", info: dict) -> str:
    """The model an agent ran on: its messages' (the most of them), else its meta's alias."""
    return (s.st.models.most_common(1)[0][0] if s.st.models else str(info.get("model") or "")) or UNKNOWN_MODEL


def _add_agent(d: dict, key: str, role: str, model: str, **vals) -> None:
    """One agent into its label's entry: its counts and model, and the same under its role in ``roles`` ({role:
    {count, cost, models}}): agents of one label can have different roles (one description given to two subagent
    types, a label with no colon used in two phases of a run)."""
    _add_to(d, key, **vals)
    _count_model(d[key], model)
    by_role = d[key].setdefault("roles", {})
    _add_to(by_role, role, count=vals.get("count", 0), cost=vals.get("cost", 0.0))
    _count_model(by_role[role], model)


def _count_model(entry: dict, model: str) -> None:
    models = entry.setdefault("models", {})
    models[model] = models.get(model, 0) + 1


def agents_of(subs: list[tuple[dict, "Scan"]]) -> dict:
    """A session's subagents apart (wi-brain-usage-workflow-agents): ``subagents``, the plain ones by label
    ({count, cost, output, tokens, models: {model: count}, roles: {role: {count, cost, models}}}); ``workflows``, each
    run by its id ({cost, agents, output, tokens, start, end, days: {day: cost}, phases: {phase: {count, cost}},
    labels: {label: {count, cost, models, roles}}}). An agent's role (:func:`role_of`) and model are what
    wi-brain-review-model-routing reads. Their cost
    is already in the session's ``cost`` (not in its ``main_cost``): this says whose it is."""
    plain: dict[str, dict] = {}
    runs: dict[str, dict] = {}
    for info, s in subs:
        tokens = sum(s.st.tokens.get(k, 0) for k in ("input", "output", "cache_read", "cache_write"))
        out = s.st.tokens.get("output", 0)
        label = info.get("label") or NO_LABEL
        if not info.get("run"):
            _add_agent(plain, label, role_of(info), _model_of(s, info), count=1, cost=s.cost, output=out,
                       tokens=tokens)
            continue
        r = runs.setdefault(info["run"], {"cost": 0.0, "agents": 0, "output": 0, "tokens": 0, "start": "", "end": "",
                                          "days": {}, "phases": {}, "labels": {}})
        r["cost"] += s.cost
        r["agents"] += 1
        r["output"] += out
        r["tokens"] += tokens
        if s.st.first_ts and (not r["start"] or s.st.first_ts < r["start"]):
            r["start"] = s.st.first_ts
        if s.st.last_ts > r["end"]:
            r["end"] = s.st.last_ts
        for day, b in s.days.items():
            r["days"][day] = r["days"].get(day, 0.0) + (b.get("cost") or 0.0)
        _add_to(r["phases"], info.get("phase") or "-", count=1, cost=s.cost)
        _add_agent(r["labels"], label, role_of(info), _model_of(s, info), count=1, cost=s.cost)
    for r in runs.values():
        r["cost"] = round(r["cost"], 4)
        r["days"] = {d: round(c, 4) for d, c in r["days"].items()}
        r["phases"], r["labels"] = _rounded(r["phases"]), _rounded(r["labels"])
    return {"subagents": _rounded(plain), "workflows": runs}


def _sum_tokens(stats) -> dict:
    out = {k: 0 for k in transcript.TOKEN_KEYS}
    for s in stats:
        for k in transcript.TOKEN_KEYS:
            out[k] += s.tokens.get(k, 0)
    return out


def sig_of(path: Path) -> tuple:
    """What tells that a session's files changed: the transcript's size and time, its subagents' count and sizes, and
    the size and time of the files their labels come from (each ``agent-<id>.meta.json``, each run's
    ``journal.jsonl``), which may be written once a transcript stopped growing."""
    st = path.stat()
    subs = transcript.subagent_files(path)
    labels = [f.with_name(f"{f.stem}.meta.json") for f in subs]
    labels += sorted({f.parent / "journal.jsonl" for f in subs if f.parent.parent.name == "workflows"})
    marks = [(m.st_size, m.st_mtime_ns) for m in (_stat(f) for f in labels) if m]
    return (st.st_size, st.st_mtime_ns, len(subs), sum(f.stat().st_size for f in subs),
            len(marks), sum(s for s, _ in marks), max((t for _, t in marks), default=0))


def _stat(path: Path):
    try:
        return path.stat()
    except OSError:
        return None


def sig_list(sig: tuple) -> list:
    return list(sig)


def scan(path: str | Path, prices: dict | None = None) -> dict:
    """The ledger row of one main transcript and its subagents' (plain ones and workflow agents, each with its
    ``transcript.agent_info``). The subagents are read first: a message one of them holds is theirs, never also its
    parent's, should the main transcript carry a copy of it (a sidechain record)."""
    p = Path(path)
    sig = sig_list(sig_of(p))
    subs, owned, journals = [], set(), {}
    for f in transcript.subagent_files(p):
        s = Scan(prices, skip=owned)
        s.feed_file(f)
        owned |= s.seen
        subs.append((transcript.agent_info(f, journals), s))
    main = Scan(prices, skip=owned)
    main.feed_file(p)
    for _, s in subs:
        main.merge(s)
    return main.row(p, sig, subs)


# --- the ledger ---

def ledger_file() -> Path:
    return paths.brain_home() / "usage" / "sessions.json"


def _ledger_shape(data: dict) -> str:
    rows = data.get("rows", {})
    if not isinstance(rows, dict):
        return "rows not an object"
    bad = sorted(k for k, r in rows.items() if not isinstance(r, dict))
    return f"row {bad[0]} not an object" if bad else ""


LEDGER_V = 2   # the ledger file's format (brain.stateio), apart from SCAN_V: a better scanner rescans rows, it does
#                not make the ledger read-only for the engine before it


def ledger(write: bool = False) -> stateio.State:
    """The ledger under brain.stateio's policy (truth-local: the rows of deleted transcripts live only here; set
    aside only to write)."""
    return stateio.load(ledger_file(), known=LEDGER_V, check=_ledger_shape, aside=write)


def load() -> dict:
    """{transcript (relative): row}; {} without a ledger."""
    return ledger().data.get("rows") or {}


def save(rows: dict, state: stateio.State | None = None) -> None:
    stateio.save(state or ledger(write=True), {"rows": rows}, indent=None, separators=(",", ":"), sort_keys=False)


def main_transcripts() -> list[Path]:
    root = paths.projects_dir()
    return sorted(root.glob("*/*.jsonl")) if root.is_dir() else []


def update(prices: dict | None = None, rescan: bool = False) -> tuple[dict, int]:
    """The ledger brought up to date with the transcripts on this machine: (rows, sessions scanned). A row whose
    transcript is gone is kept. A ledger a newer brain wrote is read, brought up to date in memory, never saved."""
    st = ledger(write=True)
    rows = st.data.get("rows") or {}
    scanned = _rescan(rows, main_transcripts(), prices, rescan)
    if scanned and st.writable:
        try:
            save(rows, st)
        except (stateio.StateError, OSError) as exc:   # a newer brain wrote it meanwhile: the rows stay in memory
            print(f"brain usage: {exc}", file=sys.stderr)
    elif scanned:
        print(f"brain usage: {st.refusal()}", file=sys.stderr)
    return rows, scanned


def _rescan(rows: dict, files: list[Path], prices: dict | None, rescan: bool = False) -> int:
    """``rows`` brought up to date in place with ``files``: each transcript whose signature changed scanned again;
    the number scanned."""
    scanned = 0
    for f in files:
        key = paths.relative_transcript(f)
        try:
            sig = sig_list(sig_of(f))
        except OSError:
            continue
        old = rows.get(key)
        if old and not rescan and old.get("sig") == sig and isinstance(old.get("v"), int) \
                and old["v"] >= SCAN_V:   # a newer scanner's row is kept as it is (its counters too)
            continue
        try:
            rows[key] = scan(f, prices)
        except OSError:
            continue
        scanned += 1
    return scanned


def fresh_rows(since: float = 0.0) -> dict:
    """The ledger's rows with the transcripts written since ``since`` (seconds since the epoch; 0: every one) scanned
    again when they changed, in memory and never saved: the brief hash of a session started after the last ``brain
    usage``, and of the parent that started it (brain.sessions.parent_of, wi-brain-brief-self-coordinator)."""
    rows = dict(load())
    files = [f for f in main_transcripts() if (s := _stat(f)) is not None and s.st_mtime >= since]
    _rescan(rows, files, None)
    return rows


def link_families(rows: list[dict]) -> dict[str, str]:
    """{child session: parent session}: a sub-session whose first prompt is the task a start_session call wrote."""
    by_key: dict[str, str] = {}
    for r in sorted(rows, key=lambda r: r.get("start") or ""):
        for k in r.get("spawned") or []:
            by_key.setdefault(k, r["session_id"])
    out = {}
    for r in rows:
        b = r.get("brief") or {}
        parent = by_key.get(b.get("key") or "") if b.get("side") else None
        if parent and parent != r["session_id"]:
            out[r["session_id"]] = parent
    return out


# --- windows and distributions ---

def parse_when(text: str | None, today: datetime) -> str:
    """``Nd``, ``Nw``, ``today``, ``yesterday``, ``last-week`` (7 days), ``last-month`` (30) or YYYY-MM-DD: a UTC
    day."""
    t = (text or "").strip().lower()
    d = today.date()
    if not t:
        return ""
    m = re.fullmatch(r"(\d+)([dw])", t)
    if m:
        return str(d - timedelta(days=int(m.group(1)) * (7 if m.group(2) == "w" else 1)))
    named = {"today": 0, "yesterday": 1, "last-week": 7, "last-month": 30}
    if t in named:
        return str(d - timedelta(days=named[t]))
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
        return t
    raise ValueError(f"{text!r}: Nd, Nw, today, yesterday, last-week, last-month or YYYY-MM-DD")


def in_window(row: dict, since: str, until: str) -> bool:
    """A session belongs to [since, until) when one of its days does."""
    return any((not since or d >= since) and (not until or d < until) for d in row.get("days") or {})


def cost_between(rows, start: datetime, end: datetime) -> float:
    """The API-price cost the sessions spent in [start, end), from their hourly buckets, a bucket cut at either end
    counted pro rata (its cost spread over its hour); a row scanned before the hours (SCAN_V 1, its transcript gone)
    from its days, spread over 24 h."""
    total = 0.0
    for r in rows:
        buckets, span = (r.get("hours"), 3600) if r.get("hours") is not None else (r.get("days"), 86400)
        for key, b in (buckets or {}).items():
            try:
                at = datetime.fromisoformat(key + (":00:00" if span == 3600 else "T00:00:00")).replace(
                    tzinfo=timezone.utc)
            except ValueError:
                continue
            lo, hi = max(at, start), min(at + timedelta(seconds=span), end)
            if hi > lo:
                total += (b.get("cost") or 0.0) * (hi - lo).total_seconds() / span
    return total


def quantiles(xs: list[float]) -> dict:
    """n, total, min, p25, median, p75, p90, max: the distribution, not only the mean."""
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return {"n": 0, "total": 0.0}

    def q(p: float) -> float:
        if len(xs) == 1:
            return xs[0]
        k = (len(xs) - 1) * p
        lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
        return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)

    return {"n": len(xs), "total": round(sum(xs), 4), "min": round(xs[0], 4), "p25": round(q(0.25), 4),
            "median": round(statistics.median(xs), 4), "p75": round(q(0.75), 4), "p90": round(q(0.9), 4),
            "max": round(xs[-1], 4)}


def usd(x) -> str:
    if not isinstance(x, (int, float)):
        return "-"
    return f"${x:,.0f}" if x >= 100 else f"${x:,.2f}"


def ktok(n) -> str:
    if not isinstance(n, (int, float)):
        return "-"
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k" if n >= 1e3 else str(int(n))


def hours(s) -> str:
    return f"{(s or 0) / 3600:.1f} h"


def now_utc() -> datetime:
    return faults.now()
