"""``brain secrets``: the apps' secrets sealed in the vault, opened at a launch by this machine's key (brain.appsecrets)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import appsecrets, config, keystore, vault

ORDER = 261   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 291
RUNS_VIA = {   # brain perf --usage: how a subcommand that may never run from the CLI is reached (brain.adoption)
    "secrets env": "wired: brain up and an apps hub's launcher open an app's secrets for its start (docs/vault.md)",
    "secrets import": "on demand: the owner's move of a plain secret file into the vault (docs/vault.md)",
    "secrets reseal": "on demand: the owner's re-seal after a recipient changed (docs/vault.md)",
    "secrets seal": "on demand: the owner, or an installer that draws a secret and pipes it in (docs/vault.md)",
}
USAGE = """\
  brain secrets status [--json]   every sealed secret of the apps (machine: $BRAIN_HOME/vault/secrets, shared: the
                 brain's secrets/), its recipients against its scope's current ones, whether this machine opens it
                 and its last opening here; at zero decryption; exit 1 when one is to re-seal or has no manifest
  brain secrets seal NAME [--machine|--shared] [--adapter age|gpg]   seal a value as the secret NAME: from standard
                 input (a generator's pipe), or asked twice, hidden, in your terminal; public keys only, unattended
  brain secrets env [--for APP] VAR=NAME...   open the names with this machine's device key and print them as JSON
                 on a pipe for a launcher (hub.ps1 launch, brain up); refuses a console; each opening logged in
                 $BRAIN_HOME/vault/opens.jsonl, never a value; the guard refuses it in an agent's tool call
  brain secrets import NAME... [--shared] [--keep]   seal the old store's plain files, check each opens back, then
                 delete them (--keep leaves them) (the owner's terminal only)
  brain secrets reseal [--apply]   the secrets whose recipients changed (a new machine, a removed key): the plan, or
                 --apply to seal them again (it opens each: the owner's terminal only)
"""


def run(args, root: Path) -> int:
    """``brain secrets``: status, seal, env, import, reseal (brain.appsecrets). Exit 2 on a refusal."""
    cfg = config.load(root)
    try:
        if args.secrets_cmd == "status":
            s = appsecrets.status(cfg)
            print(json.dumps(s, indent=1, sort_keys=True) if args.json else "\n".join(appsecrets.render_status(s)))
            return 1 if s["errors"] or s["reseal"] else 0
        if args.secrets_cmd == "seal":
            scope = "shared" if args.shared else "machine"
            if sys.stdin is not None and sys.stdin.isatty():
                value = appsecrets.ask_value(args.name)
            else:
                value = appsecrets.read_stdin()
            man = appsecrets.seal(cfg, args.name, value, scope, args.adapter)
            value = b""
            print(f"sealed {man['name']} ({man['scope']}) to {', '.join(r['name'] for r in man['recipients'])} with "
                  f"{man['adapter']}: {man['file']}")
            return 0
        if args.secrets_cmd == "env":
            if appsecrets.stdout_is_console():
                raise appsecrets.SecretsError("its output is a console: a launcher reads it on a pipe, a value never "
                                              "goes to a screen")
            out = appsecrets.env(cfg, args.pairs, args.caller or "")
            sys.stdout.write(json.dumps(out, ensure_ascii=True) + "\n")
            sys.stdout.flush()
            out = {}
            return 0
        if args.secrets_cmd == "import":
            vault.human_only("brain secrets import")
            rows = appsecrets.import_plain(cfg, args.names, "shared" if args.shared else "machine", not args.keep)
            for r in rows:
                print(f"{r['name']}: " + (f"error: {r['error']}" if r.get("error") else
                                          f"sealed ({r['sealed']})" + ("; the plain file deleted"
                                                                       if r.get("deleted") else "")))
            return 1 if any(r.get("error") for r in rows) else 0
        if args.secrets_cmd == "reseal":
            if args.apply:
                vault.human_only("brain secrets reseal --apply")
            plan = appsecrets.reseal(cfg, args.apply)
            for p in plan:
                state = "done" if p.get("done") else f"error: {p['error']}" if p.get("error") else "to re-seal"
                why = ", ".join(x for x in (f"missing: {' '.join(p['missing'])}" if p["missing"] else "",
                                            f"gone: {' '.join(p['gone'])}" if p["gone"] else "") if x)
                print(f"{state}: {p['name']} ({p['scope']}; {why})")
            print("nothing to re-seal" if not plan else "" if args.apply else "plan only: run again with --apply")
            return 1 if any(p.get("error") for p in plan) else 0
    except (vault.VaultError, keystore.KeystoreError) as exc:
        print(f"brain secrets {args.secrets_cmd}: {exc}", file=sys.stderr)
        return 2
    return 2


def register(sub, ctx) -> None:
    se = sub.add_parser("secrets", help="the apps' secrets sealed in the vault, opened at a launch by this machine's "
                                        "key (brain.appsecrets)").add_subparsers(dest="secrets_cmd", required=True)
    st = se.add_parser("status", help="every sealed secret, its recipients, whether this machine opens it")
    st.add_argument("--json", action="store_true", help="stable keys")
    sl = se.add_parser("seal", help="seal a value from standard input, or asked twice hidden in a terminal")
    sl.add_argument("name", help="the secret's name (lower case, digits, - and _)")
    scope = sl.add_mutually_exclusive_group()
    scope.add_argument("--machine", action="store_true", help="this machine's only, never in git (the default)")
    scope.add_argument("--shared", action="store_true", help="every machine's, in the brain's secrets/ (git)")
    sl.add_argument("--adapter", choices=vault.ADAPTERS, help="age or gpg (default: config's, else age, else gpg)")
    se_env = se.add_parser("env", help="open names for a launcher, as JSON on a pipe (never a console)")
    se_env.add_argument("pairs", nargs="+", metavar="VAR=NAME", help="a variable and the secret it gets (a bare NAME: "
                                                                     "its name upper-cased, - as _)")
    se_env.add_argument("--for", dest="caller", metavar="APP", help="the app it opens for, in the openings' log")
    si = se.add_parser("import", help="the old store's plain files sealed, checked, then deleted (the owner's "
                                      "terminal only)")
    si.add_argument("names", nargs="+", metavar="NAME")
    si.add_argument("--shared", action="store_true", help="seal them as shared secrets (default: this machine's)")
    si.add_argument("--keep", action="store_true", help="keep the plain files")
    sr = se.add_parser("reseal", help="the secrets whose recipients changed: a plan, or --apply (the owner's "
                                      "terminal only)")
    sr.add_argument("--apply", action="store_true", help="open each and seal it again")
