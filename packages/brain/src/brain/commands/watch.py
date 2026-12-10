"""``brain watch``: the technology watch driven by the graph (brain.watch; packages/brain/docs/watch.md): the store's
WatchSignal nodes fetched into a local history, deduplicated, and matched to the nodes that watch them, without a
model.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .. import graph, watch
from ._common import _project, _store

ORDER = 413   # its place in brain --help's list of commands (brain.commands): after brain tech
USAGE_ORDER = 333   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain watch [signals] [--json]   the store's WatchSignal nodes: source, what they read, action, who watches them,
                 their last fetch
  brain watch fetch [--signal S]... [--force] [--json]   GitHub releases (gh api), RSS or Atom feeds, the arXiv
                 API (3 s between its calls), Hacker News and Hugging Face into the project's history
                 ($BRAIN_HOME/watch/<project>.sqlite), deduplicated by URL, DOI and arXiv id; once an hour per
                 signal at most (--force), each call through the egress guard; no scheduled task
  brain watch score [--signal S]... [--json]   the entries of the broad feeds (signals with props.rubric) that the
                 graph cannot place, scored by the local model (Ollama, $OLLAMA_HOST, zero Claude token): one topic
                 scored once, the quota best at or above the threshold kept for brain watch match
  brain watch match [--apply] [--json]   the new matches (an entry fetched for a signal, naming its repo, holding
                 its terms, by its author, or kept by its rubric) and each signal's action (propose-item,
                 revisit-question, library-record, digest-only): a plan; --apply records them and writes the graph
  brain watch list [--signal S] [--days N] [--limit N] [--json]   the history, newest first, with its matches
"""


def cmd_watch(args, root: Path) -> int:
    sub_cmd = getattr(args, "watch_cmd", None) or "signals"
    project = _project(args, root).name
    try:
        store = _store(args, root)
        if sub_cmd == "signals":
            doc = watch.status(store, project)
            return _out(args, doc, watch.render_status(doc))
        if sub_cmd == "fetch":
            rows = watch.fetch(store, project, args.signal or None, force=args.force, cwd=os.getcwd())
            lines = [f"{r['signal']}  {r['status']}: {r['line']}" for r in rows] or ["no active WatchSignal to fetch"]
            _out(args, rows, lines)
            return 1 if rows and all(r["status"] == "failed" for r in rows) else 0
        if sub_cmd == "score":
            rows = watch.score(store, project, args.signal or None)
            lines = [f"{r['signal']}  {r['status']}: {r['line']}" for r in rows] or \
                ["no broad feed to score: a WatchSignal with props.rubric (and props.threshold, quota, model)"]
            _out(args, rows, lines)
            return 1 if rows and all(r["status"] == "failed" for r in rows) else 0
        if sub_cmd == "match":
            if args.apply:
                found = watch.apply(store, project)
                lines = [f"{watch.plan_line(m)} -> {m['outcome']}" for m in found]
                lines = lines or ["no new match"]
                if any(m["outcome"].startswith(("proposed wi-", "props.open")) for m in found):
                    lines.append("the graph changed: brain sync, then brain check")
            else:
                found = watch.match(store, project)
                lines = [watch.plan_line(m) for m in found]
                lines = (lines + ["a plan: --apply records them and applies the actions"]) if lines \
                    else ["no new match"]
            return _out(args, found, lines)
        days = args.days
        if days is not None and days < 1:
            print("brain: --days N: a number of days, 1 or more", file=sys.stderr)
            return 2
        since = watch.since_days(days) if days is not None else ""
        doc = watch.history(project, signal=args.signal or "", since=since, limit=args.limit)
        return _out(args, doc, watch.render_history(doc))
    except (watch.WatchError, graph.GraphError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1


def _out(args, data, lines: list[str]) -> int:
    print(json.dumps(data, ensure_ascii=False, indent=1) if getattr(args, "json", False) else "\n".join(lines))
    return 0


def register(sub, ctx) -> None:
    w = sub.add_parser("watch", help="the technology watch: the WatchSignal nodes fetched (GitHub releases, RSS or "
                                     "Atom, arXiv, Hacker News, Hugging Face) into a local history and matched to "
                                     "their nodes without a model; broad feeds scored by a local one")
    w.add_argument("--project", default=argparse.SUPPRESS, help="a registered project (same as brain --project)")
    w.add_argument("--json", action="store_true", default=False, help="stable keys")
    ws = w.add_subparsers(dest="watch_cmd")
    si = ws.add_parser("signals", help="the WatchSignal nodes and their last fetch (the same as bare brain watch)")
    fe = ws.add_parser("fetch", help="fetch the signals into the project's history (one request each)")
    fe.add_argument("--signal", action="append", help="this signal only (repeatable)")
    fe.add_argument("--force", action="store_true", help="fetch a signal fetched less than an hour ago")
    sc = ws.add_parser("score", help="score the broad feeds' entries the graph cannot place, on the local model")
    sc.add_argument("--signal", action="append", help="this signal only (repeatable)")
    ma = ws.add_parser("match", help="the new matches and their actions: a plan, --apply to record and write")
    ma.add_argument("--apply", action="store_true", help="record the matches and apply the actions (graph writes)")
    li = ws.add_parser("list", help="the history, newest first, with its matches")
    li.add_argument("--signal", help="the entries fetched for or matched to this signal")
    li.add_argument("--days", type=int, help="the entries fetched or published in the last N days")
    li.add_argument("--limit", type=int, default=50)
    for p in (si, fe, sc, ma, li):
        p.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="stable keys")


run = cmd_watch
