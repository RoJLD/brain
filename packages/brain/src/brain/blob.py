"""brain blob: the sealed object store, for the big files git must not hold (wi-brain-blob-store).

A video, a book, a dataset: its bytes stay out of git, a small **pointer** goes in, and the bytes leave the machine
only sealed client-side (brain.vault), to a folder on another disk (a mounted share, a NAS). An object is named by
the sha256 of the file in clear, so the same file is never kept twice and what comes back is proven to be what went::

    <repo>/blobs/<store>/<file>.blob.yaml          the pointer, in git (``v`` 1)
    $BRAIN_HOME/blob/blob.json                     this machine's index (truth-local, brain.stateio, ``v`` 1)
    $BRAIN_HOME/blob/<store>/<aa>/<sha256>.age     the sealed copy that waits here (.gpg with gpg)
    <remote>/.brain-blob.json                      the mark of a remote: without it, an unmounted folder looks empty
    <remote>/<store>/<aa>/<sha256>.age             the object, and beside it <sha256>.age.json, its manifest

A store takes part by its ``storage`` key (:data:`brain.classes.STORAGE_KEYS`), and a remote is named once::

    "storage": {"remotes": {"nas": {"path": "/mnt/nas/blobs", "hosts": {"box1": "N:\\\\blobs"}}}},
    "classes": {"stores": {"videos": {"class": "private", "paths": ["~/Videos/clips"],
                                      "storage": {"v": 1, "backend": "sealed", "remote": "nas"}}}}

- :func:`put` scans the file for a secret's shape, seals it, sends it when the remote answers, writes the pointer. The
  file itself is never moved nor deleted. A binary is recorded ``unscanned``, never clean.
- :func:`send` sends what waits. An object counts as sent only once its copy was read back with the right sha256.
- :func:`get` brings a file back, checked against its name. It decrypts: the owner's act, refused in an agent session.
- :func:`verify` checks the copies by hash; :func:`free` drops the sealed copies here that the remote holds, each
  read back first; :func:`check` is brain check's: every pointer in git against the copies it can see.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

import yaml

from . import classes, config, faults, graph, machine, paths, secretscan, stateio, vault

EXIT = "offsite"
BACKEND = "sealed"
INDEX_V = POINTER_V = MANIFEST_V = REMOTE_V = 1
SUFFIX = ".blob.yaml"                 # a pointer, wherever it sits in the repo
FOLDER = "blobs"                      # where put writes it by default
MARK = ".brain-blob.json"
SHA = re.compile(r"^[0-9a-f]{64}$")
SEALED = (".age", ".gpg")
SCAN_MAX = 64 << 20                   # a text file past it is not read whole into memory: unscanned, and said so
POINTER_KEYS = ("v", "sha256", "size", "class", "backend", "remote", "store", "name")


class BlobError(RuntimeError):
    """A refusal of the object store (brain blob exits 2)."""


# --- places ---
def blob_dir() -> Path:
    return paths.brain_home() / "blob"


def index_file() -> Path:
    return blob_dir() / "blob.json"


def _rel(store: str, sha: str, suffix: str) -> str:
    return f"{store}/{sha[:2]}/{sha}{suffix}"


def remote_dir(cfg: config.Config, name: str) -> Path:
    """A named remote's folder on this machine: its ``hosts`` entry, else its ``path``."""
    d = classes.remotes(cfg).get(name)
    if d is None:
        raise BlobError(f"no remote {name!r} in config.json's storage.remotes")
    raw = (d.get("hosts") or {}).get(machine.name()) or d.get("path")
    if not raw:
        raise BlobError(f"remote {name}: no path for this machine ({machine.name()})")
    p = Path(os.path.expandvars(raw)).expanduser()
    return p if p.is_absolute() else cfg.root / p


def _marked(folder: Path) -> bool:
    try:
        return isinstance(json.loads((folder / MARK).read_text(encoding="utf-8")), dict)
    except (OSError, ValueError):
        return False


def unreachable(cfg: config.Config, name: str) -> str:
    """Why a remote cannot be read now ('' when it can): its folder is absent, or without its mark (a share that is
    not mounted leaves an empty folder, which must never read as « every object is lost »)."""
    try:
        folder = remote_dir(cfg, name)
        if not folder.is_dir():
            return f"its folder {folder} is not there"
    except (BlobError, OSError) as exc:
        return str(exc)
    return "" if _marked(folder) else f"{folder} holds no {MARK}: not mounted, or nothing was ever sent"


def _open_remote(cfg: config.Config, name: str, data: dict) -> Path:
    """The remote's folder, ready to be written: marked on its first use, refused when this machine has seen its mark
    before and it is gone, or when the folder holds something else."""
    folder = remote_dir(cfg, name)
    if not folder.is_dir():
        raise BlobError(f"the remote {name} is not reachable ({folder})")
    if _marked(folder):
        return folder
    if data["remotes"].get(name, {}).get("path") == str(folder):
        raise BlobError(f"the remote {name} has lost its {MARK} ({folder}): is it mounted?")
    if any(folder.iterdir()):
        raise BlobError(f"the remote {name} ({folder}) is not empty and holds no {MARK}: give it a folder of its own")
    stateio.write_atomic(folder / MARK, json.dumps({"v": REMOTE_V, "kind": "brain.blob"}) + "\n")
    return folder


# --- the index ---
def _shape(data: dict) -> str:
    bad = sorted(k for k in ("objects", "remotes") if not isinstance(data.get(k, {}), dict))
    return f"{', '.join(bad)} not an object" if bad else ""


def load_index(write: bool = False) -> tuple[stateio.State, dict]:
    st = stateio.load(index_file(), known=INDEX_V, check=_shape, aside=write)
    if write and not st.writable:
        raise BlobError(st.refusal())
    for k in ("objects", "remotes"):
        if not isinstance(st.data.get(k), dict):
            st.data[k] = {}
    return st, st.data


def _record(change) -> None:
    """Read the index again, apply ``change(data)``, write it: another run's entries are kept."""
    st, data = load_index(write=True)
    change(data)
    try:
        stateio.save(st, data, indent=1)
    except stateio.StateError as exc:
        raise BlobError(str(exc)) from None


def _iso(now: datetime | None = None) -> str:
    return (now or faults.now()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- a store, a pointer ---
def store_of(cfg: config.Config, name: str) -> classes.Store:
    """A store that keeps its big files here, else a refusal that says what to declare."""
    try:
        s = vault.store(cfg, name)
    except vault.VaultError as exc:
        raise BlobError(str(exc)) from None
    if s.storage.get("backend") != BACKEND or not s.storage.get("remote"):
        raise BlobError(f'store {name} has no sealed storage: declare "storage": {{"v": 1, "backend": "sealed", '
                        '"remote": NAME} in its classes.stores entry')
    if classes.decide_store(s, EXIT) == "never":
        raise BlobError(f"store {name} is {s.cls}: its files never leave the machine, even sealed")
    return s


@dataclass(frozen=True)
class Pointer:
    sha256: str
    size: int
    cls: str
    remote: str
    store: str
    name: str

    @property
    def key(self) -> str:
        return f"{self.store}/{self.sha256}"

    def text(self) -> str:
        d = {"v": POINTER_V, "sha256": self.sha256, "size": self.size, "class": self.cls, "backend": BACKEND,
             "remote": self.remote, "store": self.store, "name": self.name}
        return yaml.safe_dump(d, sort_keys=False, allow_unicode=True)


def read_pointer(path: Path) -> Pointer:
    try:
        d = graph.load_yaml(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise BlobError(f"{path.name}: cannot be read ({exc.__class__.__name__})") from None
    if not isinstance(d, dict):
        raise BlobError(f"{path.name}: not a pointer")
    if d.get("v") != POINTER_V:
        raise BlobError(f"{path.name}: v {d.get('v')!r}, this engine reads {POINTER_V}")
    if d.get("backend") != BACKEND:
        raise BlobError(f"{path.name}: backend {d.get('backend')!r} is not one this engine reads")
    size, name = d.get("size"), d.get("name")
    if not SHA.match(str(d.get("sha256"))) or not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise BlobError(f"{path.name}: needs a sha256 (64 hex digits) and a size in bytes")
    if not all(isinstance(d.get(k), str) and d[k] for k in ("class", "remote", "store", "name")):
        raise BlobError(f"{path.name}: needs class, remote, store and name")
    if re.search(r"[/\\:\0]", name) or name in (".", "..") or not re.fullmatch(r"[\w.-]+", d["store"]) \
            or d["store"] in (".", ".."):
        raise BlobError(f"{path.name}: name and store are plain names, never a path")
    return Pointer(d["sha256"], size, d["class"], d["remote"], d["store"], name)


# --- copies ---
def _manifest(sealed: Path) -> dict:
    """An object's manifest ({} when it is absent, unreadable or not one)."""
    try:
        d = json.loads(sealed.with_name(sealed.name + ".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _find(folder: Path, store: str, sha: str) -> Path | None:
    """The object in a folder of objects (the local one, a remote's): complete, that is with its manifest, which is
    written last, and of the size it says."""
    for suffix in SEALED:
        f = folder / _rel(store, sha, suffix)
        try:
            if f.is_file() and _manifest(f).get("sha256") == sha and f.stat().st_size == _manifest(f).get("bytes"):
                return f
        except OSError:
            continue
    return None


def _wrong(sealed: Path) -> str:
    """'' when a sealed copy, read whole, is the one its manifest names."""
    try:
        return "" if vault._sha256(sealed) == _manifest(sealed).get("sealed_sha256") else \
            "its bytes are not the ones that were sealed"
    except OSError as exc:
        return f"cannot be read ({exc.__class__.__name__})"


def _room(folder: Path, need: int) -> None:
    free = shutil.disk_usage(folder).free
    if free < need + (need >> 6) + (1 << 20):
        raise BlobError(f"not enough room in {folder}: {human(need)} needed, {human(free)} free")


def _copy(src: Path, dst: Path) -> None:
    """A sealed object copied, read back, then its manifest: an object without its manifest is a copy cut short."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    _room(dst.parent, src.stat().st_size)
    man = _manifest(src)
    part = dst.with_name(f"{dst.name}.{machine.name()}.part")
    try:
        shutil.copyfile(src, part)
        vault.flush(part)
        if vault._sha256(part) != man.get("sealed_sha256"):
            raise BlobError("the copy's sha256 does not match: not sent")
        os.replace(part, dst)
    finally:
        part.unlink(missing_ok=True)
    stateio.write_atomic(dst.with_name(dst.name + ".json"), json.dumps(man, indent=1) + "\n")


# --- put ---
def scan(path: Path) -> dict:
    """The secret scan's verdict on the file in clear: ``clean`` for a text one read whole, else ``unscanned`` and
    why, never clean by default. A secret's shape is a refusal that names its line, never its value."""
    with path.open("rb") as fh:
        head = fh.read(secretscan.BINARY_PROBE)
    if b"\0" in head:
        return {"verdict": "unscanned", "why": "a binary file"}
    if path.stat().st_size > SCAN_MAX:
        return {"verdict": "unscanned", "why": f"a text file over {human(SCAN_MAX)}"}
    hits = secretscan.scan_file(path)
    if hits:
        raise BlobError(f"{path.name}: a secret's shape, nothing sealed: "
                        + "; ".join(f"line {n}: {what}" for n, what in hits[:5]))
    return {"verdict": "clean", "why": ""}


def _seen(path: Path) -> tuple[int, int]:
    st = path.stat()
    return st.st_size, st.st_mtime_ns


def _in_forbidden_store(cfg: config.Config, path: Path, name: str) -> None:
    """A file of a store whose class never leaves cannot leave under another store's name."""
    real = path.resolve()
    for s in classes.effective(classes.stores(cfg)[0]):
        if s.name != name and classes.decide_store(s, EXIT) == "never":
            for root in (classes.expand(m).resolve() for m in s.machine):
                if real == root or root in real.parents:
                    raise BlobError(f"{path.name} is in store {s.name}, which never leaves the machine")


def _seal(cfg: config.Config, s: classes.Store, path: Path, sha: str, verdict: dict, now, found) -> dict:
    """The file sealed into the local folder; its manifest."""
    try:
        recs = vault.for_store(cfg, s)
        need = vault.min_recipients(cfg)
        if len(recs) < need:
            raise BlobError(f"store {s.name} would be sealed to {len(recs)} recipient(s), {need} at least are needed: a "
                            "device key and the recovery key (brain vault status)")
        ad = vault.pick(cfg, recs, None, found)
        out = blob_dir() / _rel(s.name, sha, ad.suffix)
        out.parent.mkdir(parents=True, exist_ok=True)
        size, _ = before = _seen(path)
        _room(out.parent, size)
        part = out.with_name(f"{out.name}.{os.getpid()}.part")
        try:
            ad.seal(path, part, [r.key(ad.name, cfg.root) for r in recs])
            if _seen(path) != before:
                raise BlobError(f"{path.name} changed while it was sealed: put it again once it is finished")
            vault.flush(part)
            man = {"v": MANIFEST_V, "store": s.name, "class": s.cls, "sha256": sha, "size": size, "adapter": ad.name,
                   "sealed_sha256": vault._sha256(part), "bytes": part.stat().st_size, "created": _iso(now),
                   "recipients": sorted(r.fingerprint(cfg.root) for r in recs), "scan": verdict}
            os.replace(part, out)
        finally:
            part.unlink(missing_ok=True)
    except vault.VaultError as exc:
        raise BlobError(str(exc)) from None
    stateio.write_atomic(out.with_name(out.name + ".json"), json.dumps(man, indent=1) + "\n")
    return man


def _recipients(cfg: config.Config, s: classes.Store) -> list[str]:
    try:
        return sorted(r.fingerprint(cfg.root) for r in vault.for_store(cfg, s))
    except vault.VaultError as exc:
        raise BlobError(str(exc)) from None


def _held(cfg: config.Config, s: classes.Store, sha: str) -> tuple[dict, str]:
    """The manifest of a copy that already exists, sealed to the store's current recipients, and where it is
    (``here``, ``remote`` or '')."""
    want = _recipients(cfg, s)
    here = _find(blob_dir(), s.name, sha)
    if here and _manifest(here).get("recipients") == want:
        return _manifest(here), "here"
    if not unreachable(cfg, s.storage["remote"]):
        there = _find(remote_dir(cfg, s.storage["remote"]), s.name, sha)
        if there and _manifest(there).get("recipients") == want:
            return _manifest(there), "remote"
    return {}, ""


def _pointer_path(cfg: config.Config, s: classes.Store, path: Path, pointer: Path | None) -> Path:
    p = pointer or cfg.root / FOLDER / s.name / (path.name + SUFFIX)
    if not p.name.endswith(SUFFIX):
        raise BlobError(f"a pointer's name ends in {SUFFIX}: {p.name}")
    return p


def put(cfg: config.Config, store: str, path: Path, *, pointer: Path | None = None, replace: bool = False,
        now: datetime | None = None, found: dict[str, vault.Adapter] | None = None) -> dict:
    """Seal a file into the store, write its pointer, send it when the remote answers. ``path`` is left as it is."""
    load_index(write=True)      # refused before any work when it cannot be written
    s = store_of(cfg, store)
    if not path.is_file():
        raise BlobError(f"{path}: no such file")
    _in_forbidden_store(cfg, path, s.name)
    ptr = _pointer_path(cfg, s, path, pointer)
    verdict = scan(path)
    before = _seen(path)
    sha = vault._sha256(path)
    p = Pointer(sha, before[0], s.cls, s.storage["remote"], s.name, path.name)
    if ptr.exists() and not replace and read_pointer(ptr).sha256 != sha:
        raise BlobError(f"{ptr} points at another file: --replace makes it point at this one (the older object is kept)")
    man, where = _held(cfg, s, sha)
    if not man:
        man, where = _seal(cfg, s, path, sha, verdict, now, found), "new"
        if _seen(path) != before:
            raise BlobError(f"{path.name} changed while it was read: put it again once it is finished")
    _record(lambda data: _enter(data, p, man, where))
    ptr.parent.mkdir(parents=True, exist_ok=True)
    stateio.write_atomic(ptr, p.text())
    sent = send(cfg, only=p.key, now=now)
    return {"pointer": str(ptr), "store": s.name, "sha256": sha, "size": p.size, "scan": man.get("scan", verdict),
            "already": where != "new", "remote": p.remote, "waits": next((r["error"] for r in sent if r["error"]), "")}


def _enter(data: dict, p: Pointer, man: dict, where: str) -> None:
    old = data["objects"].get(p.key) or {}
    same = old.get("sealed_sha256") == man.get("sealed_sha256")
    data["objects"][p.key] = {
        "name": p.name, "size": p.size, "remote": p.remote, "at": man.get("created", ""),
        "sealed_sha256": man.get("sealed_sha256", ""), "bytes": man.get("bytes", 0), "scan": man.get("scan", {}),
        "sent": (old.get("sent", "") if same and old.get("remote") == p.remote else "")
        or (man.get("created", "") if where == "remote" else "")}


# --- send, free ---
def _split(key: str) -> tuple[str, str]:
    store, _, sha = key.rpartition("/")
    return store, sha


def _entries(data: dict) -> list[tuple[str, dict]]:
    """The index's objects this engine can read, in order."""
    return [(k, e) for k, e in sorted(data["objects"].items())
            if isinstance(e, dict) and SHA.match(_split(k)[1]) and _split(k)[0]]


def _send_one(cfg: config.Config, key: str, e: dict, data: dict) -> str:
    """'' once the object is on its remote, else why it still waits."""
    store, sha = _split(key)
    try:
        s = store_of(cfg, store)
        src = _find(blob_dir(), store, sha)
        if src is None:
            return "its sealed copy is no longer here: put the file again"
        if _manifest(src).get("recipients") != _recipients(cfg, s):
            return "sealed to keys that are no longer the store's: put the file again"
        if _wrong(src):
            return f"{_wrong(src)}: put the file again"
        folder = _open_remote(cfg, str(e.get("remote")), data)
        there = folder / _rel(store, sha, src.suffix)
        if _manifest(there).get("sealed_sha256") != _manifest(src)["sealed_sha256"] or not there.is_file() \
                or _wrong(there):
            _copy(src, there)
        return ""
    except BlobError as exc:
        return str(exc)
    except OSError as exc:
        return f"{exc.__class__.__name__}: {exc.strerror or exc}"


def send(cfg: config.Config, *, only: str = "", now: datetime | None = None) -> list[dict]:
    """Send each object that waits: one line per object, its ``error`` when it still waits."""
    _, data = load_index(write=True)
    out = []
    for key, e in _entries(data):
        if e.get("sent") or (only and key != only):
            continue
        why = _send_one(cfg, key, e, data)
        out.append({"object": key, "name": e.get("name", ""), "error": why})
        if not why:
            data["remotes"][str(e["remote"])] = {"path": str(remote_dir(cfg, str(e["remote"]))), "at": _iso(now)}
            _record(partial(_mark_sent, key, e, data["remotes"]))   # one by one: a run cut short keeps what it sent
    return out


def _mark_sent(key: str, e: dict, seen: dict, data: dict) -> None:
    name, now_there = str(e["remote"]), data["objects"].get(key)
    if isinstance(now_there, dict) and now_there.get("sealed_sha256") == e.get("sealed_sha256"):
        now_there["sent"] = seen[name]["at"]
    data["remotes"][name] = seen[name]


def free(cfg: config.Config, *, apply: bool = False) -> dict:
    """The sealed copies here whose object the remote holds: with ``apply``, each remote copy is read whole, then the
    one here deleted. The original files are never touched."""
    _, data = load_index(write=apply)
    res: dict = {"freed": [], "kept": [], "bytes": 0, "apply": apply}
    for key, e in _entries(data):
        store, sha = _split(key)
        here = _find(blob_dir(), store, sha)
        if here is None or not e.get("sent"):
            continue
        why = unreachable(cfg, str(e.get("remote")))
        there = None if why else _find(remote_dir(cfg, str(e["remote"])), store, sha)
        if not why:
            if there is None:
                why = "the remote does not hold it"
            elif _manifest(there).get("sealed_sha256") != _manifest(here).get("sealed_sha256"):
                why = "the remote's copy is another seal"
            elif apply:
                why = _wrong(there)
        if why:
            res["kept"].append({"object": key, "name": e.get("name", ""), "why": why})
            continue
        size = here.stat().st_size
        if apply:
            here.with_name(here.name + ".json").unlink(missing_ok=True)
            here.unlink()
        res["freed"].append({"object": key, "name": e.get("name", ""), "bytes": size})
        res["bytes"] += size
    return res


# --- get ---
def get(cfg: config.Config, pointer: Path, out: Path | None = None, *, identity: str = "device",
        found: dict[str, vault.Adapter] | None = None) -> dict:
    """Bring a pointer's file back to ``out`` (a folder, or a new file's path; the current folder by default), its
    sha256 checked before it takes its name. Never over an existing file."""
    vault.human_only("brain blob get")
    p = read_pointer(pointer)
    dst = out or Path.cwd()
    dst = dst / p.name if dst.is_dir() else dst
    if dst.exists():
        raise BlobError(f"{dst} exists: give another --out")
    if not dst.parent.is_dir():
        raise BlobError(f"no folder {dst.parent}")
    src, why = _find(blob_dir(), p.store, p.sha256), ""
    if src is None or _wrong(src):
        why = unreachable(cfg, p.remote)
        src = None if why else _find(remote_dir(cfg, p.remote), p.store, p.sha256)
    if src is None:
        raise BlobError(f"{p.name}: no copy here, and the remote {p.remote} "
                        + (f"cannot be read: {why}" if why else "does not hold it"))
    if _wrong(src):
        raise BlobError(f"{p.name}: {src}: {_wrong(src)}")
    _room(dst.parent, p.size)
    part = dst.with_name(dst.name + ".part")
    if part.exists():
        raise BlobError(f"{part} exists: another run is writing it, or one was cut short (delete it then)")
    try:
        ad = vault.adapter_of(src, found)
        vault._open_with(ad, src, part, vault._keys(cfg, ad, identity))
        if vault._sha256(part) != p.sha256:
            raise BlobError(f"{p.name}: what was opened is not the file of the pointer: nothing written")
        os.replace(part, dst)
    except vault.VaultError as exc:
        raise BlobError(str(exc)) from None
    finally:
        part.unlink(missing_ok=True)
    return {"file": str(dst), "size": p.size, "sha256": p.sha256}


# --- reading it ---
def verify(cfg: config.Config) -> tuple[list[tuple[str, str]], list[str]]:
    """Every copy of the index read whole, here and on the remote: (object, problem) lines, and the remotes that could
    not be read."""
    _, data = load_index()
    bad, away = [], {}
    for key, e in _entries(data):
        store, sha = _split(key)
        here, name = _find(blob_dir(), store, sha), str(e.get("remote"))
        if here is not None and _wrong(here):
            bad.append((key, f"here: {_wrong(here)}"))
        if here is None and not e.get("sent"):
            bad.append((key, "no sealed copy here, and it was never sent"))
        if not e.get("sent"):
            continue
        if name not in away:
            away[name] = unreachable(cfg, name)
        if away[name]:
            continue
        there = _find(remote_dir(cfg, name), store, sha)
        if there is None:
            bad.append((key, f"{name}: missing, or cut short"))
        elif _wrong(there):
            bad.append((key, f"{name}: {_wrong(there)}"))
    return bad, [f"{n}: {why}" for n, why in sorted(away.items()) if why]


def status(cfg: config.Config) -> dict:
    st, data = load_index()
    objs = []
    for key, e in _entries(data):
        store, sha = _split(key)
        objs.append({"object": key, "name": e.get("name", ""), "size": e.get("size", 0), "remote": e.get("remote", ""),
                     "here": _find(blob_dir(), store, sha) is not None, "sent": e.get("sent", ""),
                     "scan": (e.get("scan") or {}).get("verdict", "")})
    return {"dir": str(blob_dir()), "objects": objs, "readonly": st.refusal(),
            "remotes": {n: unreachable(cfg, n) for n in sorted(classes.remotes(cfg))},
            "waiting": sum(1 for o in objs if not o["sent"]),
            "waiting_bytes": sum(int(o["size"] or 0) for o in objs if not o["sent"])}


def human(n: int) -> str:
    if n < 1024:
        return f"{n} bytes"
    size, units = n / 1024, ["KB", "MB", "GB", "TB"]
    while size >= 1024 and len(units) > 1:
        size, _ = size / 1024, units.pop(0)
    return f"{size:.1f} {units[0]}"


def pointers(root: Path) -> list[str]:
    return [f for f in classes.tracked(root) if f.endswith(SUFFIX)]


def check(cfg: config.Config) -> tuple[list[str], list[str]]:
    """brain check: each pointer in git against its store's declaration and the copies this machine can see, by their
    manifests (sizes, not bytes: brain blob verify reads them). (errors, warnings): a missing object is an error only
    when its remote answers."""
    files = pointers(cfg.root)
    if not files:
        return [], []
    declared = {s.name: s for s in classes.stores(cfg)[0]}
    _, data = load_index()
    errors, warnings, away = [], [], {}
    for f in files:
        try:
            p = read_pointer(cfg.root / f)
        except BlobError as exc:
            errors.append(f"{f}: {exc}")
            continue
        s = declared.get(p.store)
        if s is None or s.storage.get("backend") != BACKEND:
            errors.append(f"{f}: store {p.store} declares no sealed storage in config.json")
            continue
        if s.cls != p.cls:
            errors.append(f"{f}: class {p.cls}, but store {p.store} is {s.cls}: put the file again")
        if classes.decide_store(s, EXIT) == "never":
            errors.append(f"{f}: store {p.store} is {s.cls}, which never leaves the machine")
            continue
        if p.remote not in away:
            away[p.remote] = [unreachable(cfg, p.remote), 0]
        here = _find(blob_dir(), p.store, p.sha256)
        if away[p.remote][0]:
            away[p.remote][1] += 1
            there = None
        else:
            there = _find(remote_dir(cfg, p.remote), p.store, p.sha256)
        for copy in (here, there):
            if copy is not None and _manifest(copy).get("size") != p.size:
                errors.append(f"{f}: size {p.size}, but the object says {_manifest(copy).get('size')}")
        if there is None and here is not None and not (data["objects"].get(p.key) or {}).get("sent"):
            warnings.append(f"{f}: its only sealed copy is on this machine (brain blob send)")
        elif there is None and not away[p.remote][0]:
            errors.append(f"{f}: the remote {p.remote} does not hold its object"
                          + (" any more, a sealed copy is still here" if here is not None else ""))
    for name, (why, n) in sorted(away.items()):
        if why:
            seen = (data["remotes"].get(name) or {}).get("at")
            warnings.append(f"remote {name} not read, {n} pointer(s) not checked there: {why} "
                            f"(last sent to from here: {seen or 'never'})")
    return [f"blob: {e}" for e in errors], [f"blob: {w}" for w in warnings]
