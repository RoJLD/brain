"""``brain cloud``: the Claude projects kept on the courier's branch, closed on one account and resumed on another
(brain.cloud, wi-brain-claude-projects-sync)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import cloud, courier, stream

ORDER = 266   # its place in brain --help's list of commands (brain.commands): after stream
USAGE_ORDER = 305   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain cloud [list] [--fetch] [--json]   the Claude projects whose threads keep notes on the courier's branch
                 (config.json coordination.courier.projects): their threads, what waits for the owner, whether one
                 said it can be closed
  brain cloud show NAME [--fetch] [--json]   one project: its threads, and what it still misses before it is closed
  brain cloud close NAME [--json]   reads the branch, then says what to do to close it without a loss: the sentence to
                 paste in its chat, or « ready to close » once the project itself checked and nothing changed since
  brain cloud resume NAME [--json]   reads the branch, then gives the sentence to paste in a new project, on any account
"""


def _words(p: dict) -> str:
    c = p["closing"]
    if c is None:
        return "not asked to close"
    if c["state"] == "ready":
        return (f"READY TO CLOSE, checked {cloud.age(c['at'])}" if not p["changed"] else
                f"was ready {cloud.age(c['at'])}, but changed since: {', '.join(p['changed'])}")
    if c["state"] == "closing":
        return f"not ready to close: {len(c['missing'])} missing, checked {cloud.age(c['at'])}"
    return f"resumed {cloud.age(c['at'])}" if c["state"] == "resumed" else "its closing record cannot be read"


def _counts(p: dict) -> str:
    live = [t for t in p["threads"] if not t["done"]]
    waits = sum(1 for t in live if t["waits"])
    return (f"{len(live)} open" + (f", {waits} waiting for you" if waits else "")
            + (f", {len(p['threads']) - len(live)} done" if len(live) < len(p["threads"]) else ""))


def _list(got: dict) -> None:
    for p in got["projects"]:
        print(f"{p['project']}: {_counts(p)}; {_words(p)}")
    if not got["projects"]:
        print("brain cloud: no Claude project on the branch")


def _show(p: dict, threads: bool = True) -> None:
    print(f"{p['project']}: {_counts(p)}; {_words(p)}")
    for line in (p["closing"] or {}).get("missing", []) if not cloud.ready(p) else []:
        print(f"  missing: {line}")
    for t in sorted(p["threads"] if threads else [], key=lambda t: t["done"]):
        print(f"  {t['name']} [{t['state'] or 'no state'}] {cloud.age(t['updated'])}"
              + (f"  waits for you: {t['waits']}" if t["waits"] and not t["done"] else ""))


def _paste(got: dict, what: str, name: str) -> None:
    print(f"\n  {cloud.sentence(got, what, name)}\n")


def _close(got: dict, name: str, p: dict | None) -> None:
    if p is None:
        print(f"{name} keeps nothing on the branch yet. Paste this in its chat first, then run this command again:")
        return _paste(got, "start", name)
    if cloud.ready(p):
        print(f"{name}: {_words(p)}. Stop it, but delete it only once it runs again elsewhere: "
              f"brain cloud resume {name}")
        return None
    _show(p, threads=False)
    print("Do not close it yet. Paste this in its chat, wait for its answer, then run this command again:")
    return _paste(got, "close", name)


def _resume(got: dict, name: str, p: dict) -> None:
    if not cloud.ready(p):
        print(f"{name}: {_words(p)}. What the project did not save stays in the old one: keep it "
              f"(brain cloud close {name})")
    print("Paste this in a new Claude project, its GitHub connected to this brain's repo:")
    _paste(got, "resume", name)


def run(args, root: Path) -> int:
    from .. import config
    cfg = config.load(root)
    st = stream.open_store(cfg.file.parent if cfg.file is not None else root, cfg.data)
    what = args.cloud_cmd or "list"
    why = ""
    try:
        if what in ("close", "resume") or getattr(args, "fetch", False):   # an old answer here could cost a loss
            why = courier.fetch(st, cfg.data) or ("" if st.sync else "the stream does not sync: the last fetch stands")
        got = cloud.read(st, cfg.data)
        name = getattr(args, "name", "")
        p = next((p for p in got["projects"] if p["project"] == name), None)
        if name and p is None and what != "close":
            raise cloud.CloudError(f"no Claude project {name!r} on the branch; known: "
                                   f"{', '.join(p['project'] for p in got['projects']) or 'none'}")
        said = cloud.sentence(got, what if p else "start", name) if what in ("close", "resume") else None
    except (cloud.CloudError, stream.StreamError) as exc:
        print(f"brain cloud: {exc}" + (f" ({why})" if why else ""), file=sys.stderr)
        return 2
    if why:
        print(f"brain cloud: {why}", file=sys.stderr)
    if args.json:
        rows = [{**x, "ready": cloud.ready(x) and not why} for x in ([p] if p else [] if name else got["projects"])]
        print(json.dumps({"v": cloud.V, "projects": rows, "sentence": said, "sentences": got["sentences"],
                          "error": why or None}, ensure_ascii=False, indent=1))
    elif what == "close" and why and p and cloud.ready(p):
        print(f"{name} was ready when last read, which is not proof enough to close it: run this again once the branch "
              "can be read")
    else:
        {"list": lambda: _list(got), "show": lambda: _show(p), "close": lambda: _close(got, name, p),
         "resume": lambda: _resume(got, name, p)}[what]()
    return 0


def register(sub, ctx) -> None:
    import argparse
    p = sub.add_parser("cloud", help="the Claude projects in the cloud: what they keep, closing one, resuming it")
    s = p.add_subparsers(dest="cloud_cmd")
    for name, help_ in (("list", "the projects and whether one can be closed"), ("show", "one project's threads"),
                        ("close", "what to do to close one without a loss"), ("resume", "how to resume one elsewhere")):
        c = s.add_parser(name, help=help_)
        if name != "list":
            c.add_argument("name", metavar="NAME", help="the project, as its folder on the branch")
        if name in ("list", "show"):
            c.add_argument("--fetch", action="store_true", default=argparse.SUPPRESS, help="read the remote first")
        c.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    p.add_argument("--fetch", action="store_true", help="read the remote first")
    p.add_argument("--json", action="store_true")
