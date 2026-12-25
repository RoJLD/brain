"""``brain blob``: the sealed object store, for the big files git must not hold (brain.blob)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import blob, config, vault

ORDER = 266   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 294   # its usage lines' place in brain --help's epilog
RUNS_VIA = {   # brain perf --usage: how a subcommand that may never run from the CLI is reached (brain.adoption)
    "blob put": "on demand: once a store declares its sealed storage (docs/blob.md)",
    "blob send": "on demand: brain blob put sends by itself when the remote answers",
    "blob get": "on demand: the owner's act, to bring a file back",
    "blob verify": "on demand: a check by hand of every copy against its sha256",
    "blob status": "on demand: brain check reads the pointers",
    "blob free": "on demand: when the sealed copies here take too much room",
}
USAGE = """\
  brain blob put STORE FILE... [--pointer PATH] [--replace] [--json]   a big file kept out of git: scanned for secrets,
                 sealed through brain vault, sent to the store's remote (config.json storage.remotes) when it answers,
                 its pointer written in the repo (blobs/STORE/FILE.blob.yaml, to commit); FILE is left as it is; exit 1
                 when an object waits for its remote, 2 on a refusal
  brain blob send [--json]   send what waits, each copy read back by sha256; exit 1 when an object still waits
  brain blob get POINTER [--out PATH] [--identity FILE|-]   bring the file back, checked by sha256, never over an
                 existing one; it decrypts: your own terminal only
  brain blob status [--json]   the remotes, and each object: here, sent or waiting
  brain blob verify   read every copy whole, here and on the remote; exit 1 on a wrong or missing one, or a remote that
                 cannot be read
  brain blob free [--apply]   the sealed copies here that the remote holds (the plan; --apply reads each remote copy
                 whole, then deletes the one here, never your file)
"""


def _put(cfg, args) -> int:
    if args.pointer and len(args.files) > 1:
        raise blob.BlobError("--pointer goes with one FILE")
    rows, refused = [], 0
    for f in args.files:
        try:
            rows.append(blob.put(cfg, args.store, Path(f), pointer=Path(args.pointer) if args.pointer else None,
                                 replace=args.replace))
        except blob.BlobError as exc:   # one file refused: the others go on
            print(f"brain blob put: {exc}", file=sys.stderr)
            refused += 1
            continue
        if not args.json:
            r = rows[-1]
            print(f"{Path(f).name}: {blob.human(r['size'])}, " + ("already sealed" if r["already"] else "sealed")
                  + (f", waits: {r['waits']}" if r["waits"] else f", on {r['remote']}")
                  + (f" (not scanned for secrets: {r['scan'].get('why')})"
                     if r["scan"].get("verdict") != "clean" else ""))
            print(f"  pointer to commit: {r['pointer']}")
    if args.json:
        print(json.dumps(rows, indent=1, sort_keys=True))
    return 2 if refused else 1 if any(r["waits"] for r in rows) else 0


def _send(cfg, args) -> int:
    rows = blob.send(cfg)
    if args.json:
        print(json.dumps(rows, indent=1, sort_keys=True))
    else:
        for r in rows:
            print(f"waits: {r['name']}: {r['error']}" if r["error"] else f"sent: {r['name']}")
        if not rows:
            print("nothing waits")
    return 1 if any(r["error"] for r in rows) else 0


def _status(cfg, args) -> int:
    s = blob.status(cfg)
    if args.json:
        print(json.dumps(s, indent=1, sort_keys=True))
        return 0
    print(f"objects: {len(s['objects'])}, {s['waiting']} waiting ({blob.human(s['waiting_bytes'])})")
    for name, why in s["remotes"].items():
        print(f"remote {name}: " + (f"not read: {why}" if why else "reachable"))
    for o in s["objects"]:
        print(f"  {o['object'][:-52]}  {o['name']}  {blob.human(o['size'])}  "
              + (f"on {o['remote']}" if o["sent"] else "waiting: one sealed copy, here")
              + (", a sealed copy here" if o["here"] and o["sent"] else ""))
    if s["readonly"]:
        print(f"read-only: {s['readonly']}")
    return 0


def _verify(cfg, args) -> int:
    bad, away = blob.verify(cfg)
    for key, why in bad:
        print(f"{key}: {why}")
    for line in away:
        print(f"not read: {line}")
    if not bad and not away:
        print("blob: every copy matches its sha256")
    return 1 if bad or away else 0


def _free(cfg, args) -> int:
    res = blob.free(cfg, apply=args.apply)
    for r in res["freed"]:
        print(("freed: " if args.apply else "to free: ") + f"{r['name']} ({blob.human(r['bytes'])})")
    for r in res["kept"]:
        print(f"kept: {r['name']}: {r['why']}")
    print(f"{blob.human(res['bytes'])} " + ("freed" if args.apply else "to free: run again with --apply"))
    return 0


def _get(cfg, args) -> int:
    r = blob.get(cfg, Path(args.pointer), Path(args.out) if args.out else None, identity=args.identity)
    print(f"{r['file']}: {blob.human(r['size'])}, its sha256 checked")
    return 0


def cmd_blob(args, root: Path) -> int:
    """``brain blob``: put, send, get, status, verify, free (brain.blob). Exit 2 on a refusal."""
    try:
        return {"put": _put, "send": _send, "get": _get, "status": _status, "verify": _verify,
                "free": _free}[args.blob_cmd](config.load(root), args)
    except (blob.BlobError, vault.VaultError, OSError) as exc:
        print(f"brain blob {args.blob_cmd}: {exc}", file=sys.stderr)
        return 2


def register(sub, ctx) -> None:
    bp = sub.add_parser("blob", help="the sealed object store: big files out of git, a pointer in it (brain.blob)"
                        ).add_subparsers(dest="blob_cmd", required=True)
    p = bp.add_parser("put", help="seal a file into a store, send it to the store's remote, write its pointer")
    p.add_argument("store", metavar="STORE", help="a store of config.json's classes.stores with a sealed storage")
    p.add_argument("files", nargs="+", metavar="FILE", help="the files, left as they are")
    p.add_argument("--pointer", metavar="PATH", help="the pointer's path (default: blobs/STORE/FILE.blob.yaml)")
    p.add_argument("--replace", action="store_true", help="a pointer that names another file now names this one")
    p.add_argument("--json", action="store_true", help="stable keys")
    p = bp.add_parser("send", help="send the objects that wait for their remote")
    p.add_argument("--json", action="store_true", help="stable keys")
    p = bp.add_parser("get", help="bring a pointer's file back (it decrypts: your own terminal only)")
    p.add_argument("pointer", metavar="POINTER", help="a .blob.yaml file")
    p.add_argument("--out", metavar="PATH", help="a folder, or the new file's path (default: the current folder)")
    p.add_argument("--identity", default="device", metavar="FILE|-",
                   help="a key file, or - to type the key (default: this machine's device key)")
    p = bp.add_parser("status", help="the remotes, and each object: here, sent or waiting")
    p.add_argument("--json", action="store_true", help="stable keys")
    bp.add_parser("verify", help="read every copy whole and compare its sha256")
    p = bp.add_parser("free", help="drop the sealed copies here that the remote holds (the plan)")
    p.add_argument("--apply", action="store_true", help="do it, each remote copy read whole first")


run = cmd_blob
