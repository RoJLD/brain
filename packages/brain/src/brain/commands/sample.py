"""``brain sample``: the machine's counters and one process snapshot, every S seconds for D, as JSON lines, then the
peaks (brain.sample; spec-brain-perf-observatory slice 1); ``--tick``: one sample into the machine's history, what its
scheduler runs every minute (brain.sampletick, slice 2)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import sample

ORDER = 272   # its place in brain --help's list of commands (brain.commands): after resources
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands): a machine-wide command
NO_PROJECT = ("sample",)   # the machine is no project's
FOR, EVERY = "1m", "5s"
USAGE_ORDER = 256   # its usage lines' place in brain --help's epilog, after brain resources'
USAGE = """\
  brain sample [--for D] [--every S] [--out FILE] [--json]   the machine sampled every S (default 5s, 1s at least)
                 for D (default 1m), one JSON line a sample (sample.schema.json, v 1): the CPU and its busiest core,
                 the committed and available memory, each fixed drive's free space, the disk I/O, the network, and
                 one process snapshot (the top 5 processes by CPU and by memory with their ancestors: pid, ppid,
                 name, CPU %, MiB; names only, never a command line); then the peaks: when the CPU, the memory,
                 the disk and the network peaked and what was on top. --out FILE appends the lines to FILE (the
                 peaks then go to stdout, else to stderr); Ctrl+C stops it and still prints the peaks (exit 130).
                 Run it beside a suite or a lot to read its own peak (brain.sample)
  brain sample --read FILE [--json]   the peaks of a file brain sample --out wrote, or of a day of the machine's
                 history (<BRAIN_HOME>/ledger/machine-<yyyy-mm-dd>.jsonl)
  brain sample --tick [--json]   one sample over the time since the last tick, appended to the machine's history: the
                 counters and every process counted once under its owner (a session, a suite, an MCP server, a brain
                 command, docker, the top others by name; never a command line); the day's first tick adds the Brain's
                 sizes and turns the days beyond the last 30 into hourly aggregates kept for good. A scheduled task runs it every
                 minute (projects.yaml schedules:, {command: sample --tick, every: 1m}, applied by {owner}); brain
                 alerts warns when the ticks stop (brain.sampletick)
"""


def register(sub, ctx) -> None:
    sp = sub.add_parser("sample", help="the machine's counters and one process snapshot every S for D, as JSON "
                                       "lines, then the peaks (zero token)")
    sp.add_argument("--for", dest="for_", metavar="D", help=f"how long to sample (5m, 1h; default {FOR})")
    sp.add_argument("--every", metavar="S", help=f"the interval (default {EVERY}, 1s at least)")
    sp.add_argument("--out", metavar="FILE", help="append the samples to FILE instead of printing them")
    sp.add_argument("--read", metavar="FILE", help="sample nothing: the peaks of a file --out wrote")
    sp.add_argument("--tick", action="store_true", help="one sample over the time since the last tick, appended to the "
                                                         "machine's history: what a scheduled task runs every minute")
    sp.add_argument("--json", action="store_true", help="the peaks as JSON (--tick: the line written)")


def _say_peaks(lines: list[dict], as_json: bool, stream) -> None:
    doc = sample.peaks(lines)
    print(json.dumps(doc, ensure_ascii=False, indent=1) if as_json else "\n".join(sample.render(doc)), file=stream)


def _tick(as_json: bool) -> int:
    from .. import sampletick, shutdown
    try:
        line, path = sampletick.tick()
    except shutdown.Busy:   # not an error: the minute is the other tick's
        print("brain sample: another tick is running, nothing to add")
        return 0
    except OSError as exc:
        print(f"brain sample: --tick: {exc}", file=sys.stderr)
        return 1
    pct = line["cpu"].get("pct")
    print(json.dumps(line, ensure_ascii=False) if as_json else
          f"brain sample: tick appended to {path} (CPU {f'{pct:g} %' if pct is not None else 'unknown yet'}, "
          f"{line['cost_ms']:g} ms)")
    return 0


def early(args) -> int:
    if args.tick:
        if args.for_ or args.every or args.out or args.read:
            print("brain sample: --tick takes one sample into the machine's history, not with --for, --every, --out "
                  "or --read", file=sys.stderr)
            return 2
        return _tick(args.json)
    try:
        if args.read:
            _say_peaks(sample.read(Path(args.read)), args.json, sys.stdout)
            return 0
        for_s, every_s = sample.seconds(args.for_ or FOR, "--for"), sample.seconds(args.every or EVERY,
                                                                                             "--every")
        out = Path(args.out) if args.out else None
        if out:
            out.parent.mkdir(parents=True, exist_ok=True)
        fh = open(out, "a", encoding="utf-8", newline="\n") if out else None  # noqa: SIM115 - closed below
        try:
            def write(line: dict) -> None:
                stream = fh or sys.stdout
                stream.write(json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n")
                stream.flush()   # a sampler stopped from outside leaves whole lines
            lines, stopped = sample.record(for_s, every_s, write)
        finally:
            if fh:
                fh.close()
    except (sample.SampleError, OSError) as exc:
        print(f"brain sample: {exc}", file=sys.stderr)
        return 1
    _say_peaks(lines, args.json, sys.stdout if out else sys.stderr)
    return 130 if stopped else 0
