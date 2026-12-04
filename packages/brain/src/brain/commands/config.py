"""``brain config``: the personal brain's config.json resolved: owner, registry, rules, memory, records, engine pin,
public repos, denied terms, secrets by name; ``brain config list|get|set|unset``: its settings contract
(brain.configset), what a settings app reads and writes it through.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .. import config, configset, status

ORDER = 210   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 240   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain config [--json] [--keys] [--check]   the personal brain's config.json resolved (owner, registry, rules,
                 memory, records, engine pin, public repos and how many denied terms, secrets by name, the machine's
                 pointer); --keys: every key it may hold (from schemas/config.schema.json); --check: exit 1 when it
                 breaks the contract
  brain config list [--json]   every key of the contract: value (null when config.json does not hold it), default,
                 source (config.json or default), kind (bool, int, number, enum, path, text, list, object), allowed
                 values, purpose; lists and objects counted in text; a value naming a person, user, host, account,
                 recipient, header or variable masked in both
  brain config get KEY [--json]   one key, as list gives it
  brain config set KEY VALUE [--apply] [--json]   the plan (from -> to), nothing written; --apply types the value,
                 checks the whole file as it would be (--check), writes config.json in its own layout and logs the
                 change to <BRAIN_HOME>/ledger/config-<yyyy-mm>.jsonl. A scalar key only; an owner-only key
                 (schemas/config.settings.json: identity, floor, guards, secrets, vault, public, engine.pin...) is
                 refused: it moves by a reviewed PR
  brain config unset KEY [--apply] [--json]   the key back to its default (removed, with the objects it empties)
"""


def _say_refused(exc: Exception, as_json: bool) -> int:
    if as_json:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=1))
    else:
        print(f"brain config: refused: {exc}", file=sys.stderr)
    return 1


def _settings(args, root: Path) -> int:
    """brain config list, get, set and unset (brain.configset)."""
    cmd = args.config_cmd
    try:
        if cmd in ("list", "get"):
            cfg = config.load(root)
            rows = configset.rows(cfg) if cmd == "list" else [configset.row(configset.setting(args.key), cfg.data)]
            if args.json:
                print(json.dumps({"file": str(cfg.file) if cfg.file else None,
                                  **({"keys": rows} if cmd == "list" else rows[0])}, ensure_ascii=False, indent=1))
                return 0
            for r in rows:
                value = configset.shown(r["value"] if r["source"] == config.FILE else r["default"], r["kind"])
                facts = [r["kind"] + (f" {'|'.join(map(str, r['allowed']))}" if r["allowed"] else ""),
                         r["source"]] + (["owner only"] if r["owner_only"] else [])
                print("\n".join(status._row(r["key"], f"{value} ({', '.join(facts)}) {r['purpose']}".rstrip())))
            return 0
        change = configset.plan(root, args.key, args.value if cmd == "set" else None)
        if args.apply:
            configset.apply(change)   # written and logged before anything is printed
    except configset.Refused as exc:
        return _say_refused(exc, args.json)
    if args.json:
        print(json.dumps(change.as_dict(), ensure_ascii=False, indent=1))
    else:
        print(change.line())
        for w in change.warnings:
            print(f"warning: already in {config.FILE}: {w}")
    return 0


def cmd_config(args, root: Path) -> int:
    """The personal brain's config.json resolved; --keys: what it may hold; --check: exit 1 when it breaks the
    contract (brain.config); list, get, set, unset: its settings contract (brain.configset)."""
    if getattr(args, "config_cmd", None):
        return _settings(args, root)
    if args.keys:
        for k, text in config.keys():
            print("\n".join(status._row(k, text)))
        return 0
    errors = config.check(root)
    data = config.describe(config.load(root))
    if args.json:
        print(json.dumps({"config": data, "errors": errors}, ensure_ascii=False, indent=1, sort_keys=True))
    else:
        print(f"{data['file'] or 'no ' + config.FILE + ' (the defaults)'}: owner {data['owner']} ({data['kind']}"
              + (f", tenant {data['tenant']}" if data["tenant"] else "") + ")")
        engine = data["engine"]
        deny = ", ".join(f"{k} {n}" for k, n in data["deny"].items() if n)
        for label, text in (("registry", data["registry"]), ("rules", ", ".join(data["rules"])),
                            ("memory", data["memory"]), ("records", data["records"]), ("source", data["source"]),
                            ("claude", "{plugin}@{marketplace}".format(**data["claude"])
                             + (f" from {data['claude']['source']}" if data["claude"]["source"] else "")),
                            ("engine", f"{engine['repo']}@{engine['pin']}" if engine else
                             "not pinned (config.json engine: {repo, pin}, the tag the installer installs)"),
                            ("personal", data["personal"] or "no pointer ($BRAIN_PERSONAL, <BRAIN_HOME>/personal.json)"),
                            ("public", ", ".join(data["public_repos"])), ("denied", deny),
                            ("allowed", ", ".join(data["allow"])), ("secrets", ", ".join(data["secrets"]))):
            print("\n".join(status._row(label, text or "-")))
        for e in errors:
            print(f"error: {e}")
    return 1 if args.check and errors else 0


def register(sub, ctx) -> None:
    cf = sub.add_parser("config", help="the personal brain's config.json resolved: owner, registry, rules, memory, "
                                       "records, engine pin, public repos, denied terms, secrets by name; list, get, "
                                       "set, unset: its settings contract")
    cf.add_argument("--keys", action="store_true", help="every key config.json may hold, and what it holds")
    cf.add_argument("--check", action="store_true", help="exit 1 when config.json breaks the contract")
    cf.add_argument("--json", action="store_true", help="stable keys")
    # --project after config too, as before its subcommands (brain.cli adds it to leaf commands only)
    cf.add_argument("--project", default=argparse.SUPPRESS, help="a registered project (same as brain --project)")
    csub = cf.add_subparsers(dest="config_cmd")
    ls = csub.add_parser("list", help="every key of the contract: value, default, source, kind, allowed values, "
                                      "purpose (masked where it names someone)")
    ls.add_argument("--json", action="store_true", help="stable keys")
    gt = csub.add_parser("get", help="one key of the contract, as list gives it")
    gt.add_argument("key", help="a dotted key (brain config list names them)")
    gt.add_argument("--json", action="store_true", help="stable keys")
    st = csub.add_parser("set", help="the plan of setting a scalar key (from -> to); --apply: check the whole file, "
                                     "write config.json in its own layout, log the change")
    st.add_argument("key", help="a dotted scalar key (bool, int, number, enum, path, text) that is not owner-only")
    st.add_argument("value", help="true or false, a number, one of the allowed values, a text; null where allowed")
    st.add_argument("--apply", action="store_true", help="write it (after the whole-file check) and log it")
    st.add_argument("--json", action="store_true", help="stable keys")
    un = csub.add_parser("unset", help="the plan of putting a scalar key back to its default; --apply: remove it "
                                       "(and the objects it leaves empty), log it")
    un.add_argument("key", help="a dotted scalar key that is not owner-only")
    un.add_argument("--apply", action="store_true", help="write it (after the whole-file check) and log it")
    un.add_argument("--json", action="store_true", help="stable keys")


run = cmd_config
