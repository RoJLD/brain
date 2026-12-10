"""``brain stream``: this machine's seat stream on its ``machines/<machine>`` branch (brain.stream,
wi-brain-seat-stream): its state, the machines it reads, a heartbeat."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .. import stream

ORDER = 263   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 302   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain stream [status] [--fetch] [--json]   this machine's seat stream: its branch machines/<machine> in the private
                 repo <BRAIN_HOME>/stream/<key>/repo.git, the remote (config.json coordination.stream.remote, else the
                 brain repo's origin; a public one refused), whether it syncs, the last push and fetch, the machines
                 read and each seat's last heartbeat
  brain stream beat [--item ID] [--json]   a heartbeat of this session's seat (seat, session, item, time; no prompt,
                 no text) appended to its stream and pushed when it syncs
"""


def _store(root: Path) -> tuple[stream.Store, object]:
    from .. import config
    cfg = config.load(root)
    return stream.open_store(cfg.file.parent if cfg.file is not None else root, cfg.data), cfg


def _status(args, root: Path) -> int:
    st, cfg = _store(root)
    sync = stream.fetch(st) if args.fetch else None
    s = stream.state(st)
    beats = stream.last_beats(st)
    data = {"machine": st.machine, "branch": st.branch, "repo": st.repo.as_posix(), "remote": st.url or None,
            "sync": st.sync, "tip": stream.tip(st) or None, "pushed": s.get("pushed"), "fetched": s.get("fetched"),
            "machines": stream.machines(st), "beats": beats, "fetch": sync.as_dict() if sync else None,
            "fetch_minutes": stream.fetch_minutes(cfg.data)}
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return 0
    print(f"machine   {st.machine} ({st.branch})")
    print(f"repo      {st.repo.as_posix()}")
    print(f"remote    {st.url or 'none'}; sync {'on' if st.sync else 'off'}")
    print(f"pushed    {s.get('pushed') or 'never'}; fetched {s.get('fetched') or 'never'}")
    if sync and sync.error:
        print(f"fetch     {sync.error}")
    print(f"machines  {', '.join(data['machines']) or 'none yet'}")
    for seat_, rec in sorted(beats.items()):
        print(f"beat      {seat_}  {rec.get('at')}" + (f"  {rec['item']}" if rec.get("item") else ""))
    return 0


def _beat(args, root: Path) -> int:
    from .. import msg
    who = msg.me()
    st, _ = _store(root)
    rec = stream.beat_record(who.seat, who.session, args.item or "")
    stream.append(st, "beat", who.writer(), rec, f"beat {who.seat}")
    sync = stream.push(st)
    if args.json:
        print(json.dumps({"beat": rec, "sync": sync.as_dict()}, ensure_ascii=False, indent=1))
    else:
        print(f"beat {who.seat} at {rec['at']}: {'pushed' if sync.pushed else sync.error or sync.skipped}")
    return 0


def run(args, root: Path) -> int:
    from .. import msg
    try:
        return _beat(args, root) if args.stream_cmd == "beat" else _status(args, root)
    except (stream.StreamError, msg.MsgError) as exc:
        print(f"brain stream: {exc}", file=sys.stderr)
        return 2


def register(sub, ctx) -> None:
    p = sub.add_parser("stream", help="this machine's seat stream (machines/<machine>): state, heartbeats")
    s = p.add_subparsers(dest="stream_cmd")
    # the flags of the bare form and of its subcommands: a subcommand's default never overwrites a flag given before
    # it (argparse.SUPPRESS), so brain stream --json status is JSON too
    st = s.add_parser("status", help="the stream's state, the machines read, the last heartbeats")
    st.add_argument("--fetch", action="store_true", default=argparse.SUPPRESS, help="read the remote first")
    st.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    b = s.add_parser("beat", help="a heartbeat of this session's seat")
    b.add_argument("--item", help="the item it works on")
    b.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    p.add_argument("--fetch", action="store_true", help="read the remote first")
    p.add_argument("--json", action="store_true")
