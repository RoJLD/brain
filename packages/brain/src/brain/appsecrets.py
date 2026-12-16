"""brain secrets: the apps' secrets sealed in the vault, opened by each machine's own key at a launch.

A secret is one sealed file and its manifest, in one of two scopes:

- **machine**: ``$BRAIN_HOME/vault/secrets/<name>.age``, sealed to this machine's device key and the recovery key
  (and the brain's hardware keys), never in git: what only this machine uses (its local broker's passwords);
- **shared**: ``<the brain's root>/secrets/<name>.age``, sealed to every device recipient and the recovery key (the
  recipients of the store ``app-secrets`` when config.json declares it, else the root's), carried to every machine by
  ``git pull``: what every machine uses (an API key, an app's push key). A machine removed later still opens the
  copies in git's history: its removal means new values, not only a re-seal.

The manifest beside each file (``<name>.age.json``) names its scope, its recipients (names, kinds, fingerprints), when
it was sealed and the sealed file's sha256: never the value, never a hash of it.

Sealing needs no secret (public keys), so ``seal`` runs anywhere: the value comes from standard input (a generator's
pipe) or is asked twice, hidden, in a terminal. Opening is the vault's human act, with one exception: ``env`` opens
the names a launcher asks (``hub.ps1 launch``, ``brain up``) with this machine's device key and hands them to the
launcher on a pipe, refusing a console, so an app started from any process gets its secrets; every opening is one
line in ``$BRAIN_HOME/vault/opens.jsonl`` (time, name, scope, the launcher's ``--for``, whether an agent's session
was set), never a value. The guard refuses ``brain secrets env`` in an agent's tool call (brain.gestures); one user
account is not a barrier between its own processes, which the runbook says (docs/vault.md, « The apps' secrets »).
``import`` (a plain file of the old store into the vault) and ``reseal --apply`` decrypt or read a stored secret:
the owner's terminal only.
"""

from __future__ import annotations

import getpass
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from . import __version__, classes, config, keystore, paths, vault

SCOPES = ("machine", "shared")
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,99}$")         # a file name; an apps hub's manifests use the same
ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,99}$")
MAX_BYTES = 65536
SHARED_STORE = "app-secrets"   # the classes store of the shared secrets, when config.json declares it
SHARED_DIR = "secrets"         # under the brain's root
MANIFEST_V = 1
OPENS = "opens.jsonl"


class SecretsError(vault.VaultError):
    """A refusal or a failure of brain secrets: its message never holds a value."""


def check_name(name: str) -> str:
    if not isinstance(name, str) or not NAME.match(name):
        raise SecretsError(f"{name!r} is not a secret's name (lower case, digits, - and _, 100 at most)")
    return name


def machine_dir() -> Path:
    return vault.vault_dir() / "secrets"


def shared_dir(cfg: config.Config) -> Path:
    return cfg.root / SHARED_DIR


def scope_dir(cfg: config.Config, scope: str) -> Path:
    if scope not in SCOPES:
        raise SecretsError(f"scope is one of {', '.join(SCOPES)}")
    return machine_dir() if scope == "machine" else shared_dir(cfg)


def _shared_store(cfg: config.Config) -> classes.Store:
    try:
        return vault.store(cfg, SHARED_STORE)
    except vault.VaultError:
        return classes.Store(SHARED_STORE, "confidential")


def recipients(cfg: config.Config, scope: str) -> list[vault.Recipient]:
    """Whom a secret of that scope is sealed to. machine: this machine's device key, the recovery and hardware keys
    of the root (another machine's device key never); shared: the shared store's recipients."""
    if scope == "shared":
        return vault.for_store(cfg, _shared_store(cfg))
    recs = vault.for_store(cfg, classes.Store("vault", "sealed"))
    mine = vault.device().get("name", "")
    return [r for r in recs if r.kind in ("recovery", "hardware") or (r.kind == "device" and r.name == mine)]


def _floors(cfg: config.Config, scope: str, recs: list[vault.Recipient]) -> None:
    need = vault.min_recipients(cfg)
    if len(recs) < need:
        why = ("this machine has no declared device key (brain vault status)" if scope == "machine"
               and not any(r.kind == "device" for r in recs) else "brain vault status lists them")
        raise SecretsError(f"a {scope} secret would be sealed to {len(recs)} recipient(s): {need} at least, a device "
                           f"key and the recovery key ({why})")
    if not any(r.kind == "recovery" for r in recs):
        raise SecretsError(f"a {scope} secret needs the recovery key among its recipients (brain vault status)")
    if scope == "machine" and not any(r.kind == "device" for r in recs):
        raise SecretsError("a machine secret needs this machine's own device key among its recipients: declare it "
                           "(brain vault status prints the line), else nothing here could open it")


def _files(cfg: config.Config) -> list[tuple[str, Path]]:
    """(scope, sealed file) of every secret, the machine's first."""
    out = []
    for scope in SCOPES:
        d = scope_dir(cfg, scope)
        if d.is_dir():
            out += [(scope, f) for f in sorted(d.iterdir()) if f.is_file() and f.suffix in (".age", ".gpg")]
    return out


def _name_of(f: Path) -> str:
    return f.name[:-len(f.suffix)]


def find(cfg: config.Config, name: str) -> tuple[str, Path] | None:
    """(scope, sealed file) of a secret, the machine's scope first; None when it is sealed nowhere."""
    check_name(name)
    for scope, f in _files(cfg):
        if _name_of(f) == name:
            return scope, f
    return None


def manifest(f: Path) -> dict:
    try:
        data = json.loads(f.with_name(f.name + ".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _value(data: bytes) -> bytes:
    """A secret's value: one text, its trailing line end dropped, not empty, 64 KB at most."""
    data = data.rstrip(b"\r\n")
    if not data.strip():
        raise SecretsError("an empty value: nothing sealed")
    if len(data) > MAX_BYTES:
        raise SecretsError(f"a value over {MAX_BYTES} bytes: nothing sealed")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise SecretsError("a value that is not UTF-8 text: nothing sealed (encode a binary key)") from None
    return data


def _seal_bytes(ad: vault.Adapter, data: bytes, dst: Path, keys: list[str]) -> None:
    """age reads the value on its standard input (never a file in clear); gpg from a private file removed after."""
    if isinstance(ad, vault.Age):
        ad.encrypt(keys, "-o", str(dst), stdin=data)
        return
    with vault._private_dir("as") as tmp:
        src = tmp / "value"
        src.write_bytes(data)
        ad.seal(src, dst, keys)


def _open_bytes(cfg: config.Config, ad: vault.Adapter, src: Path, keys: list | None = None) -> bytes:
    """Open with this machine's device key (then its previous one mid-rotation), or the ``keys`` given: age writes the
    value to its standard output, captured here; gpg into a private file removed after."""
    keys = keys if keys is not None else vault._keys(cfg, ad, "device")
    if not isinstance(ad, vault.Age):
        with vault._private_dir("ao") as tmp:
            dst = tmp / "value"
            vault._open_with(ad, src, dst, keys)
            return dst.read_bytes()
    last: vault.VaultError | None = None
    for _how, ident in keys:
        r = vault._run([*ad.cmd, "-d", "-i", "-", str(src)], stdin=ident + "\n")
        if r.returncode == 0:
            return r.stdout
        try:
            vault._fail(r, "age: open")
        except vault.VaultError as exc:
            last = exc
    raise last or SecretsError("no key to open it with")


def seal(cfg: config.Config, name: str, value: bytes, scope: str = "machine", adapter: str | None = None,
         now: datetime | None = None, found: dict | None = None, resealing: bool = False) -> dict:
    """Seal one value as the secret ``name`` of ``scope``: the sealed file and its manifest replace the old ones
    atomically. Unattended: public keys only. A name sealed in the other scope is refused (one name, one secret),
    unless ``resealing`` the copy already there, which is replaced only once the new one opened with this machine's key
    (when it is one of its recipients). Each seal is a line of the openings' log (``action`` seal, whether
    it replaced a value, whether an agent's session was set), never the value."""
    check_name(name)
    data = _value(value)
    other = [sc for sc, f in _files(cfg) if _name_of(f) == name and sc != scope]
    if other and not resealing:
        raise SecretsError(f"{name} is already a {other[0]} secret: one name, one secret (remove it there first)")
    replaced = (scope_dir(cfg, scope) / f"{name}.age").exists() or (scope_dir(cfg, scope) / f"{name}.gpg").exists()
    recs = recipients(cfg, scope)
    _floors(cfg, scope, recs)
    ad = vault.pick(cfg, recs, adapter, found)
    d = scope_dir(cfg, scope)
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{name}{ad.suffix}"
    part = out.with_name(out.name + ".part")
    mpart = out.with_name(out.name + ".json.part")
    try:
        _seal_bytes(ad, data, part, [r.key(ad.name, cfg.root) for r in recs])
        mine = vault.device_opens(cfg, ad, recs) if resealing else None
        if mine and _open_bytes(cfg, ad, part, [("ident", mine)]) != data:
            raise SecretsError("the new copy does not open to the same value: the old one is kept")
        data = b""
        vault.flush(part)
        t = vault._now(now)
        man = {"v": MANIFEST_V, "name": name, "scope": scope, "adapter": ad.name, "sealed": vault._iso(t),
               "recipients": [{"name": r.name, "kind": r.kind, "fingerprint": r.fingerprint(cfg.root)} for r in recs],
               "sha256": vault._sha256(part), "file": out.name, "engine": __version__}
        mpart.write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")
    except BaseException:   # a failed seal leaves the old copy as it was, and nothing half-written beside it
        part.unlink(missing_ok=True)
        mpart.unlink(missing_ok=True)
        raise
    for stale in (d / f"{name}{s}" for s in (".age", ".gpg")):   # an adapter change leaves no second copy
        if stale != out and stale.exists():
            stale.unlink()
            stale.with_name(stale.name + ".json").unlink(missing_ok=True)
    os.replace(part, out)
    os.replace(mpart, out.with_name(out.name + ".json"))
    _log({"at": man["sealed"], "name": name, "scope": scope, "action": "reseal" if resealing else "seal",
          "replaced": replaced, "agent": vault.agent_session(), "ok": True})
    return man


def ask_value(name: str, read=None) -> bytes:
    """The value asked twice, hidden, in the owner's terminal: a mismatch or an empty value is refused."""
    if vault.agent_session():
        raise SecretsError("a value is never typed in an agent's session: pipe a generator's output, or seal it in "
                           "your own terminal")
    read = read or getpass.getpass
    first = read(f"{name} (hidden): ")
    if read(f"{name} again: ") != first:
        raise SecretsError("the two entries differ: nothing sealed")
    return first.encode("utf-8")


def _log(entry: dict) -> None:
    """One line of the openings' log; a log that cannot be written is said on stderr and stops nothing."""
    f = vault.vault_dir() / OPENS
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
    except OSError as exc:
        print(f"brain secrets: the openings' log {f} could not be written ({type(exc).__name__})", file=sys.stderr)


def open_many(cfg: config.Config, names: list[str], caller: str = "", now: datetime | None = None,
              found: dict | None = None) -> tuple[dict[str, str], list[str], dict[str, str]]:
    """(values by name, the names sealed nowhere, why each other one did not open): each opening logged, never a
    value. A launcher's open (``brain secrets env``, ``brain up``), allowed in an agent's session (logged as such)."""
    values: dict[str, str] = {}
    missing: list[str] = []
    errors: dict[str, str] = {}
    agent = vault.agent_session()
    for name in dict.fromkeys(names):
        try:
            hit = find(cfg, name)
        except SecretsError as exc:
            errors[name] = str(exc)
            continue
        if hit is None:
            missing.append(name)
            continue
        if len({sc for sc, g in _files(cfg) if _name_of(g) == name}) > 1:
            errors[name] = "sealed in both scopes: brain secrets status names them; remove one"
            continue
        scope, f = hit
        entry = {"at": vault._iso(vault._now(now)), "name": name, "scope": scope, "for": caller, "agent": agent}
        try:
            ad = vault.adapter_of(f, found)
            values[name] = _value(_open_bytes(cfg, ad, f)).decode("utf-8")
            entry["ok"] = True
        except (vault.VaultError, keystore.KeystoreError, OSError) as exc:
            errors[name] = str(exc) if not isinstance(exc, OSError) else type(exc).__name__
            entry.update(ok=False, error=errors[name])
        _log(entry)
    return values, missing, errors


def env_pairs(specs: list[str]) -> list[tuple[str, str]]:
    """VAR=name pairs (a bare name: its variable is the name upper-cased, - as _)."""
    out = []
    for s in specs:
        var, sep, name = s.partition("=")
        if not sep:
            var, name = s.upper().replace("-", "_"), s
        if not ENV_NAME.match(var):
            raise SecretsError(f"{var!r} is not an environment variable's name")
        out.append((var, check_name(name)))
    return out


def env(cfg: config.Config, specs: list[str], caller: str = "", found: dict | None = None) -> dict:
    """What ``brain secrets env`` prints on its pipe: ``{"values": {VAR: value}, "missing": [VAR], "errors":
    {VAR: why}}`` (v 1)."""
    pairs = env_pairs(specs)
    values, missing, errors = open_many(cfg, [n for _, n in pairs], caller, found=found)
    return {"v": 1, "values": {v: values[n] for v, n in pairs if n in values},
            "missing": [v for v, n in pairs if n in missing], "errors": {v: errors[n] for v, n in pairs if n in errors}}


def last_opens(limit: int = 2000) -> dict[str, dict]:
    """The last opening of each name on this machine (opens.jsonl's tail)."""
    f = vault.vault_dir() / OPENS
    try:
        lines = f.read_text(encoding="utf-8").splitlines()[-limit:]
    except OSError:
        return {}
    out: dict[str, dict] = {}
    for ln in lines:
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if isinstance(e, dict) and isinstance(e.get("name"), str) and "action" not in e:   # an opening
            out[e["name"]] = e
    return out


def status(cfg: config.Config) -> dict:
    """Every sealed secret, at zero decryption: its scope, recipients against its scope's current ones (missing,
    gone: to re-seal), whether this machine's device key is among them, and this machine's last opening of it."""
    dev = vault.device().get("name", "")
    declared, _ = vault.recipients(cfg)
    dev_fp = declared[dev].fingerprint(cfg.root) if dev in declared else ""
    opened = last_opens()
    rows, errors = [], []
    current: dict[str, dict[str, str]] = {}
    for scope in SCOPES:
        try:
            current[scope] = {r.name: r.fingerprint(cfg.root) for r in recipients(cfg, scope)}
        except vault.VaultError as exc:
            current[scope] = {}
            errors.append(f"{scope}: {exc}")
    for scope, f in _files(cfg):
        man = manifest(f)
        had = {r.get("name"): r.get("fingerprint") for r in man.get("recipients") or [] if isinstance(r, dict)}
        want = current[scope]
        missing = sorted(n for n, fp in want.items() if had.get(n) != fp)
        gone = sorted(n for n in had if n not in want)
        rows.append({"name": _name_of(f), "scope": scope, "file": str(f), "sealed": man.get("sealed", ""),
                     "recipients": sorted(had), "missing": missing, "gone": gone,
                     # this machine's recipient is among them, by name: after a rotation its old key still opens
                     # it (the previous key) and missing names it until the re-seal
                     "here": bool(dev_fp) and dev in had,
                     "opened": (opened.get(_name_of(f)) or {}).get("at", ""),
                     "manifest": bool(man)})
        if not man:
            errors.append(f"{f.name}: no manifest beside it (seal it again)")
    names = [r["name"] for r in rows]
    errors += [f"{n}: sealed in both scopes (a launch refuses it): remove one" for n in sorted(set(names))
               if names.count(n) > 1]
    return {"v": 1, "device": dev, "secrets": rows, "errors": errors,
            "reseal": [r["name"] for r in rows if r["missing"] or r["gone"]]}


def render_status(s: dict) -> list[str]:
    if not s["secrets"]:
        out = ["no sealed secret (brain secrets seal NAME)"]
    else:
        out = [f"{'name':28} {'scope':8} {'here':5} {'last opened here':21} recipients"]
        for r in s["secrets"]:
            extra = "".join([f"; missing: {', '.join(r['missing'])}" if r["missing"] else "",
                             f"; gone: {', '.join(r['gone'])}" if r["gone"] else ""])
            out.append(f"{r['name']:28} {r['scope']:8} {'yes' if r['here'] else 'no':5} {r['opened'] or '-':21} "
                       f"{', '.join(r['recipients'])}{extra}")
    if s["reseal"]:
        out.append(f"to re-seal: {', '.join(s['reseal'])} (brain secrets reseal --apply, in your own terminal)")
    out += [f"error: {e}" for e in s["errors"]]
    return out


def reseal(cfg: config.Config, apply: bool = False, now: datetime | None = None, found: dict | None = None) -> list:
    """The secrets whose recipients are not their scope's current ones; ``apply`` opens each with this machine's
    device key and seals it again (the owner's terminal: the CLI refuses an agent's session)."""
    s = status(cfg)
    plan = [r for r in s["secrets"] if r["name"] in s["reseal"]]
    if not apply:
        return plan
    for r in plan:
        f = Path(r["file"])
        try:
            _proven_recovery(cfg, f, r["scope"])
            data = _open_bytes(cfg, vault.adapter_of(f, found), f)
            seal(cfg, r["name"], data, r["scope"], now=now, found=found, resealing=True)
            r["done"] = True
        except (vault.VaultError, OSError) as exc:   # one locked file or a full disk: the others go on
            r["error"] = str(exc) if isinstance(exc, vault.VaultError) else f"{type(exc).__name__}: {exc}"
        data = b""
    return plan


def _proven_recovery(cfg: config.Config, f: Path, scope: str) -> None:
    """Refused: a re-seal that would leave the recovery key a secret has for one never drilled on this machine (a
    miscopied paper would be the only way back), as for the sealed files (brain.rotation)."""
    recs = [r for r in recipients(cfg, scope) if r.kind == "recovery"]
    now_fps = {r.fingerprint(cfg.root) for r in recs}
    had = {r.get("fingerprint") for r in manifest(f).get("recipients") or [] if isinstance(r, dict)
           and r.get("kind") == "recovery"}
    if not had - now_fps:
        return
    st = vault.load_state()
    if not any(vault.drilled_at(st, r.name, r.fingerprint(cfg.root)) for r in recs):
        raise SecretsError("it would leave its recovery key for one never drilled: brain vault canary, then brain vault "
                           "drill <recovery> in your own terminal, then reseal")


def import_plain(cfg: config.Config, names: list[str], scope: str = "machine", delete: bool = True,
                 now: datetime | None = None, found: dict | None = None) -> list[dict]:
    """The old store's plain files (``$BRAIN_SECRET_<NAME>``, else ``<BRAIN_HOME>/secrets/<name>``) sealed one by one,
    opened back and compared, then deleted (``delete``). The owner's terminal only: it reads a stored secret."""
    out = []
    for name in names:
        src = plain_file(check_name(name))
        row = {"name": name, "from": str(src)}
        try:
            data = _value(src.read_bytes())
        except OSError:
            row["error"] = "no plain file"
            out.append(row)
            continue
        except SecretsError as exc:
            row["error"] = str(exc)
            out.append(row)
            continue
        try:
            seal(cfg, name, data, scope, now=now, found=found)
            hit = find(cfg, name)
            back = _value(_open_bytes(cfg, vault.adapter_of(hit[1], found), hit[1])) if hit else b""
            if back != data:
                raise SecretsError("the sealed copy does not open back to the same value: the plain file is kept")
            row["sealed"] = scope
            if delete:
                src.unlink()
                row["deleted"] = True
        except vault.VaultError as exc:
            row["error"] = str(exc)
        data = back = b""
        out.append(row)
    return out


def plain_file(name: str) -> Path:
    """The old store's file of a secret, as the stacks' bundles and an apps hub name it: the path in
    ``$BRAIN_SECRET_<NAME>``, else ``<BRAIN_HOME>/secrets/<name>``."""
    override = os.environ.get("BRAIN_SECRET_" + re.sub(r"[^A-Z0-9]", "_", name.upper()))
    return Path(override).expanduser() if override else paths.brain_home() / "secrets" / name


def read_stdin() -> bytes:
    return sys.stdin.buffer.read() if sys.stdin is not None else b""


def stdout_is_console() -> bool:
    try:
        return sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False
