"""``brain sample``: the machine's counters and one process snapshot, every S seconds for D, as JSON lines, then the
peaks (brain.sample; spec-brain-perf-observatory slice 1)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import sample

ORDER = 272   # its place in brain --help's list of commands (brain.commands): after resources
PHASE = "early"   # its handlers: early only, before any root is resolved (brain.commands): a machine-wide command
NO_PROJECT = ("sample",)   # the machine is no project's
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
  brain sample --read FILE [--json]   the peaks of a file brain sample --out wrote
"""


def register(sub, ctx) -> None:
    sp = sub.add_parser("sample", help="the machine's counters and one process snapshot every S for D, as JSON "
                                       "lines, then the peaks (zero token)")
    sp.add_argument("--for", dest="for_", metavar="D", default="1m", help="how long to sample (5m, 1h; default 1m)")
    sp.add_argument("--every", metavar="S", default="5s", help="the interval (default 5s, 1s at least)")
    sp.add_argument("--out", metavar="FILE", help="append the samples to FILE instead of printing them")
    sp.add_argument("--read", metavar="FILE", help="sample nothing: the peaks of a file --out wrote")
    sp.add_argument("--json", action="store_true", help="the peaks as JSON")


def _say_peaks(lines: list[dict], as_json: bool, stream) -> None:
    doc = sample.peaks(lines)
    print(json.dumps(doc, ensure_ascii=False, indent=1) if as_json else "\n".join(sample.render(doc)), file=stream)


def early(args) -> int:
    try:
        if args.read:
            _say_peaks(sample.read(Path(args.read)), args.json, sys.stdout)
            return 0
        for_s, every_s = sample.seconds(args.for_, "--for"), sample.seconds(args.every, "--every")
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
