"""brain vault: seal stores to public recipients (wi-brain-vault; spec-brain-vault-heirs-identity §3.3, §3.4).

Sealing needs no secret, only opening does. A store leaves the machine sealed client-side to the **public** keys of
its recipients (age, gpg as the fallback, both adapters around their command), unattended, with no private key in a
hook, a scheduled task's command line or the repo. Opening is a human act in the owner's own terminal: ``brain vault
open``, ``drill`` and ``device init`` refuse to run in an agent session (:func:`agent_session`).

The keys, from config.json's ``vault`` (public keys only; ``brain vault recipient add`` refuses anything private)::

    "vault": {"adapter": "age", "min_recipients": 2,
              "recipients": {"box1": {"kind": "device", "age": "age1...", "host": "box1"},
                             "recovery": {"kind": "recovery", "age": "age1..."},
                             "box1-gpg": {"kind": "device", "gpg": "vault/keys/box1-gpg.asc"}},
              "tenants": {"team-z": ["z-ada", "z-bob"]}}

- **device**: one per machine, created by ``brain vault device init`` straight into the OS keystore
  (brain.keystore), its public half printed to declare; the canary opens with it, unattended.
- **recovery**: offline, on paper, created by the owner in their own terminal (``age-keygen``), later split for the
  heirs (wi-brain-heirs); a recipient of everything sealed, proven by the yearly drill (``brain vault drill``).
- **hardware**, **person**: a YubiKey (age-plugin-yubikey), a member's key.

age refuses classic and post-quantum keys (``age1pq1...``) in one file, so a vault's keys are all of one class
(:func:`mix` names the key to change before anything is written); ``brain vault reseal --pq`` moves them all at once
(brain.vaultmove, wi-brain-vault-pq-recipients).

A store (brain.classes) is sealed to the union of the root's recipients (those no scope node and no tenant names,
filtered by their optional ``classes``) and the recipients the nodes of its scope chain add (``vault: {recipients}``
in scopes.yaml, spec-brain-scope-tree §3.9); a ``tenant:<id>`` store to its tenant's recipients only. Every seal
needs ``min_recipients`` (two at least: a device key and the recovery key); a ``resident`` or ``secret`` store never
leaves, even sealed.

The proof (the lesson of a backup that failed four times unseen): ``brain vault canary``, daily, seals a fresh
random nonce to each recipient alone, then opens what this machine can open (its device key) and compares the
digests; ``brain health vault`` fails when a canary is missing, failing or older than ``canary_hours`` (26), and
warns when the recovery key was never drilled or not for a year. Everything lives in ``$BRAIN_HOME/vault``:
``state.json``, ``device.json`` (public facts), ``canary/``, ``sealed/<store>/`` (each with a manifest).
"""

from __future__ import annotations

import base64
import getpass
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import __version__, classes, config, faults, keystore, paths, stateio
from .msgseal import post_quantum   # how the two classes of age keys are told apart, in one place

CHECK = "vault"                          # brain health vault
KINDS = ("device", "recovery", "hardware", "person")
ADAPTERS = ("age", "gpg")
MIN_RECIPIENTS = 2
CANARY_HOURS = 26
DUE_MARGIN = 2   # brain vault canary --due: due this many hours before brain health vault would fail
DRILL_DAYS = 400
NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
AGE_KEY = re.compile(r"^age1[0-9a-z]{20,}$")                      # X25519 and plugin recipients, bech32 lower case
SSH_KEY = re.compile(r"^(ssh-ed25519|ssh-rsa) [A-Za-z0-9+/]+={0,3}( \S.*)?$")
PRIVATE = re.compile(r"AGE-SECRET-KEY-|AGE-PLUGIN-[A-Z0-9-]+-1|PRIVATE KEY")   # what never enters the repo
PGP_PUBLIC = "BEGIN PGP PUBLIC KEY BLOCK"
VAULT_KEYS = {"adapter", "min_recipients", "canary_hours", "recipients", "tenants"}
RECIPIENT_KEYS = {"kind", "age", "gpg", "host", "classes", "why"}
AGENT_ENV = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "BRAIN_AGENT_SESSION")
AGE_SECRET = re.compile(r"^AGE-(SECRET-KEY(-PQ)?|PLUGIN-[A-Z0-9-]+)-1[0-9A-Z]+$")   # an identity line, never stored
KEY_PROMPT = ("the SECRET key, the AGE-SECRET-KEY-... line (not the public age1... key), hidden as you paste or "
              "type it, then Enter: ")
PQ_AGE = (1, 3)           # the first age that seals to, and makes, post-quantum keys (age-keygen -pq)
PQ_DEFAULT_AGE = (1, 4)   # the first age whose plain age-keygen makes post-quantum keys
PQ_MOVE = "brain vault reseal --pq"       # the plan of the move of every key (brain.vaultmove)
CLASSIC, PQ = "classic", "post-quantum"
BOILERPLATE = re.compile(r"report unexpected or unhelpful errors")   # age's last line after any error: not the error
NOT_ON_PATH = "not found on this terminal's PATH (a terminal opened before the install misses it: open a new one)"
# the owner's steps, generic, at the tag of the engine that runs (main may be ahead of it)
RUNBOOK = f"https://github.com/RoJLD/brain/blob/v{__version__}/packages/brain/docs/vault.md"


class VaultError(RuntimeError):
    """A refusal or a failure of the vault: its message never holds a key."""


def agent_session() -> str:
    """The variable that marks an agent's session ('' in the owner's own terminal): opening, drilling and creating a
    key refuse to run there. Decrypting is a human act (spec §3.4)."""
    return next((v for v in AGENT_ENV if os.environ.get(v)), "")


def human_only(what: str) -> None:
    var = agent_session()
    if var:
        raise VaultError(f"{what} is a human act: run it in your own terminal, not in an agent session ({var} is set)")


def ask_key(read=None, prompt: str = KEY_PROMPT) -> str:
    """The owner's age key, typed or pasted in their terminal and hidden (no echo, nothing in the scrollback, Enter
    ends it, the same in every terminal); checked for its shape, then handed to age on its stdin and never written. A
    stdin that is not a terminal (a pipe, a terminal Python cannot hide input in) gives its first line."""
    if read is None:
        read = getpass.getpass if sys.stdin is not None and sys.stdin.isatty() else _read_line
    try:
        key = read(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        raise VaultError("no key given: nothing opened") from None
    if key.startswith("age1"):
        raise VaultError("that is the public key (age1...): give the secret line, AGE-SECRET-KEY-...; nothing opened")
    if not AGE_SECRET.match(key):
        raise VaultError("that is not an age secret key (a line that starts with AGE-SECRET-KEY-1 or "
                         "AGE-SECRET-KEY-PQ-1): nothing opened")
    return key


def _read_line(prompt: str) -> str:
    print(prompt, end="", flush=True)
    line = sys.stdin.readline() if sys.stdin is not None else ""
    if not line:
        raise EOFError
    return line


def paste_prompt(windows: bool | None = None) -> str:
    """How to end a key block pasted for gpg, which reads it from the terminal itself: the console's end of input."""
    if os.name == "nt" if windows is None else windows:
        return "paste the key block and press Enter, then Ctrl+Z alone on the new line and Enter: it ends the input"
    return "paste the key block and press Enter, then Ctrl+D: it ends the input"


def vault_dir() -> Path:
    return paths.brain_home() / "vault"


def _now(now: datetime | None = None) -> datetime:
    return (now or faults.now()).astimezone(timezone.utc)


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s: str) -> datetime | None:
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _patience(src: Path) -> int:
    """How long an adapter may take over a file: five minutes, and more for a big one (a slow disk's 5 MB/s)."""
    return 300 + src.stat().st_size // (5 << 20)


def _run(argv: list[str], *, stdin: bytes | str | None = None, inherit: bool = False,
         timeout: int = 300) -> subprocess.CompletedProcess:
    """Run an adapter's command: stdin given (bytes or text), or inherited from the terminal (the owner types or
    pastes a key the brain never reads), else closed. stderr is kept for the error message, never a key."""
    data = stdin.encode("utf-8") if isinstance(stdin, str) else stdin
    try:
        r = subprocess.run(argv, input=data, capture_output=True, timeout=timeout,
                           stdin=None if (data is not None or inherit) else subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise VaultError(f"{Path(argv[0]).name}: {type(exc).__name__}: {exc}") from None
    return r


def _fail(r: subprocess.CompletedProcess, what: str) -> None:
    if r.returncode:
        err = r.stderr.decode("utf-8", "replace").strip().splitlines() if r.stderr else []
        tail = next((ln for ln in reversed(err) if ln.strip() and not BOILERPLATE.search(ln)), "")
        raise VaultError(f"{what} failed (exit {r.returncode})" + (f": {tail}" if tail and not PRIVATE.search(tail)
                                                                    else ""))


@contextmanager
def _private_dir(prefix: str, short: bool = False):
    """A temporary folder under $BRAIN_HOME/vault/tmp (``short``: under the system's temporary folder, for gpg's
    agent sockets, whose path is limited to about 100 characters), its owner's only, removed whatever happens."""
    base = None if short else vault_dir() / "tmp"
    if base is not None:
        base.mkdir(parents=True, exist_ok=True)
    d = Path(tempfile.mkdtemp(prefix=prefix, dir=base))
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


# --- adapters ---
def _which(*names: str) -> list[str]:
    for n in names:
        p = shutil.which(n)
        if p:
            return [p]
    return []


class Adapter:
    name = ""
    suffix = ""

    def found(self) -> bool:
        raise NotImplementedError

    def seal(self, src: Path, dst: Path, keys: list[str]) -> None:
        raise NotImplementedError

    def open(self, src: Path, dst: Path, ident: str | None = None, ident_file: Path | None = None) -> None:
        """Open with the keystore's value (``ident``), a key file the owner points at, or neither: the owner gives
        the key in the terminal (age: ``ask_key``, hidden; gpg reads its key block itself, ``paste_prompt``)."""
        raise NotImplementedError

    def keygen(self, label: str, pq: bool | None = None) -> tuple[str, str]:
        """(the keystore value, the public key: an age recipient or an armored gpg key). ``pq``: the class of an age
        key, post-quantum or classic (None: whatever the tool makes)."""
        raise NotImplementedError

    def public_id(self, key: str) -> str:
        """What device.json compares: the age recipient, or the gpg key file's fingerprint."""
        raise NotImplementedError


class Age(Adapter):
    """age (or rage): ``-r`` per recipient, the identity on standard input (``-i -``), never on a command line."""
    name, suffix = "age", ".age"

    def __init__(self, cmd: list[str] | None = None, keygen_cmd: list[str] | None = None):
        self.cmd = cmd if cmd is not None else _which("age", "rage")
        self.keygen_cmd = keygen_cmd if keygen_cmd is not None else _which("age-keygen", "rage-keygen")

    def found(self):
        return bool(self.cmd)

    def version(self) -> tuple[int, int] | None:
        """age's (major, minor); None when it does not say (rage, a build without a version)."""
        try:
            r = _run([*self.cmd, "--version"], timeout=30) if self.cmd else None
        except VaultError:
            return None
        m = re.match(r"v?(\d+)\.(\d+)", r.stdout.decode("utf-8", "replace").strip()) if r and not r.returncode else None
        return (int(m[1]), int(m[2])) if m else None

    def encrypt(self, keys: list[str], *args: str, stdin: bytes | None = None, timeout: int = 300) -> None:
        """``age -e`` to every key: the one door of the vault's seals. A mix of the two classes is refused before age
        runs (the callers name the recipients first: :func:`mix`)."""
        pq = [post_quantum(k) for k in keys]
        if any(pq) and not all(pq):
            raise VaultError("age refuses to mix post-quantum and classic keys in one file: nothing sealed (brain vault "
                             "status names the key to change)")
        argv = [*self.cmd, "-e"]
        for k in keys:
            argv += ["-r", k]
        try:
            _fail(_run([*argv, *args], stdin=stdin, timeout=timeout), "age: seal")
        except VaultError as exc:
            if any(pq):
                raise VaultError(f"{exc}: a post-quantum key (age1pq1...) needs age {_dotted(PQ_AGE)} or later on this "
                                 "machine (age --version)") from None
            raise

    def seal(self, src, dst, keys):
        self.encrypt(keys, "-o", str(dst), str(src), timeout=_patience(src))

    def open(self, src, dst, ident=None, ident_file=None):
        if ident_file is not None:
            r = _run([*self.cmd, "-d", "-i", str(ident_file), "-o", str(dst), str(src)], timeout=_patience(src))
        else:
            key = ident if ident is not None else ask_key()
            r = _run([*self.cmd, "-d", "-i", "-", "-o", str(dst), str(src)], stdin=key + "\n",
                     timeout=_patience(src))
        _fail(r, "age: open")

    def keygen(self, label, pq=None):
        if not self.keygen_cmd:
            raise VaultError("age-keygen not found")
        r = _run([*self.keygen_cmd, *self._class_flag(pq)])
        _fail(r, "age-keygen")
        lines = r.stdout.decode("utf-8", "replace").splitlines()
        ident = next((ln.strip() for ln in lines if ln.startswith("AGE-SECRET-KEY-")), "")
        pub = next((ln.split(":", 1)[1].strip() for ln in lines if ln.lower().startswith("# public key:")), "")
        if not ident:
            raise VaultError("age-keygen printed no identity")
        pub = pub or self.derive(ident)
        if pq is not None and post_quantum(pub) != pq:
            raise VaultError(f"age-keygen made a {key_class(pub)} key, not a {PQ if pq else CLASSIC} one: not kept")
        return ident, pub

    def _class_flag(self, pq: bool | None) -> list[str]:
        """age-keygen's option for a class: ``-pq`` since age 1.3; ``-pq=false`` there for a classic key, since age
        1.4 makes post-quantum ones by default (an older age-keygen has no such option and makes classic ones)."""
        if pq is None:
            return []
        v = self.version()
        if pq:
            if v is not None and v < PQ_AGE:
                raise VaultError(f"age {_dotted(v)} makes no post-quantum key: install age {_dotted(PQ_AGE)} or later "
                                 "first")
            return ["-pq"]
        return ["-pq=false"] if v is not None and v >= PQ_AGE else []

    def derive(self, ident: str) -> str:
        """The public key of an identity (``age-keygen -y``, the identity on its standard input)."""
        if not self.keygen_cmd:
            raise VaultError("age-keygen not found")
        r = _run([*self.keygen_cmd, "-y"], stdin=ident + "\n")
        _fail(r, "age-keygen -y")
        return r.stdout.decode().strip()

    def public_id(self, key):
        return key


class Gpg(Adapter):
    """gpg, keyring-free: a fresh home per call, ``--recipient-file`` per public key, the device key imported from the
    keystore into that home for one decryption, the home and its agent removed after. Git for Windows' gpg (MSYS)
    takes its home as /c/... (a ':' is refused in its socket names)."""
    name, suffix = "gpg", ".gpg"

    def __init__(self, cmd: list[str] | None = None):
        self.cmd = cmd if cmd is not None else _which("gpg")
        self._msys: bool | None = None

    def found(self):
        return bool(self.cmd)

    def msys(self) -> bool:
        if self._msys is None:
            r = _run([*self.cmd, "--version"], timeout=30)
            home = next((ln for ln in r.stdout.decode("utf-8", "replace").splitlines() if ln.startswith("Home:")), "")
            self._msys = home.split(":", 1)[1].strip().startswith("/") if home else False
        return self._msys

    def home(self, d: Path) -> str:
        s = str(d)
        if self.msys() and re.match(r"^[A-Za-z]:[\\/]", s):
            return "/" + s[0].lower() + s[2:].replace("\\", "/")
        return s

    @contextmanager
    def _home(self):
        with _private_dir("bv-", short=True) as d:
            try:
                yield d
            finally:
                gpgconf = shutil.which("gpgconf")
                if gpgconf:
                    _run([gpgconf, "--homedir", self.home(d), "--kill", "gpg-agent"], timeout=30)

    def _gpg(self, home: Path, *args: str, **kw) -> subprocess.CompletedProcess:
        return _run([*self.cmd, "--batch", "--no-tty", "--homedir", self.home(home), *args], **kw)

    def seal(self, src, dst, keys):
        argv = ["--yes", "--trust-model", "always"]
        for k in keys:
            argv += ["--recipient-file", k]
        with self._home() as h:
            _fail(self._gpg(h, *argv, "--output", str(dst), "--encrypt", str(src), timeout=_patience(src)), "gpg: seal")

    def open(self, src, dst, ident=None, ident_file=None):
        with self._home() as h:
            if ident is not None:
                _fail(self._gpg(h, "--import", stdin=base64.b64decode(ident)), "gpg: import the device key")
                r = self._gpg(h, "--yes", "--pinentry-mode", "loopback", "--passphrase", "", "--output", str(dst),
                              "--decrypt", str(src), timeout=_patience(src))
            else:
                if ident_file is not None:
                    _fail(self._gpg(h, "--import", str(ident_file)), "gpg: import the key")
                else:
                    print(paste_prompt())
                    _fail(self._gpg(h, "--import", inherit=True), "gpg: import the key")
                r = _run([*self.cmd, "--no-tty", "--homedir", self.home(h), "--yes", "--output", str(dst),
                          "--decrypt", str(src)], inherit=True, timeout=_patience(src))
            _fail(r, "gpg: open")

    def keygen(self, label, pq=None):
        with self._home() as h:
            _fail(self._gpg(h, "--passphrase", "", "--pinentry-mode", "loopback", "--quick-gen-key",
                            f"brain vault {label}", "default", "default", "never"), "gpg: key generation")
            sk = self._gpg(h, "--export-secret-keys")
            _fail(sk, "gpg: export the device key")
            pub = self._gpg(h, "--armor", "--export")
            _fail(pub, "gpg: export the public key")
        return base64.b64encode(sk.stdout).decode("ascii"), pub.stdout.decode("ascii")

    def public_id(self, key):
        """The fingerprint of the primary key in an armored public key file."""
        with self._home() as h:
            r = self._gpg(h, "--with-colons", "--show-keys", key)
            _fail(r, "gpg: read a public key")
        for ln in r.stdout.decode("utf-8", "replace").splitlines():
            if ln.startswith("fpr:"):
                return ln.split(":")[9]
        raise VaultError(f"gpg: no fingerprint in {Path(key).name}")


def adapters() -> dict[str, Adapter]:
    """The adapters, found or not (brain vault status says which)."""
    return {"age": Age(), "gpg": Gpg()}


# --- recipients ---
@dataclass
class Recipient:
    name: str
    kind: str
    age: str = ""
    gpg: str = ""                       # an armored public key file, relative to the brain's root
    host: str = ""
    classes: list[str] = field(default_factory=list)
    why: str = ""

    def key(self, adapter: str, root: Path) -> str:
        if adapter == "age":
            return self.age
        return str((root / self.gpg).resolve()) if self.gpg else ""

    def fingerprint(self, root: Path) -> str:
        """A short public digest of the recipient's keys, to compare sets without printing them."""
        h = hashlib.sha256(self.age.encode())
        if self.gpg and (root / self.gpg).is_file():
            h.update((root / self.gpg).read_bytes())
        return h.hexdigest()[:16]


def _dotted(v: tuple[int, int]) -> str:
    return ".".join(map(str, v))


def key_class(key: str) -> str:
    return PQ if post_quantum(key) else CLASSIC


def mix(recs: list[Recipient]) -> str:
    """Why age would refuse to seal to ``recs`` in one file: their age keys are not all of one class. It names each
    class's recipients and the ones to change: those whose class is not the recovery key's (on paper, the hardest to
    change), the classic ones when the recovery keys do not say. '' when they are of one class."""
    by = {c: [r.name for r in recs if r.age and key_class(r.age) == c] for c in (PQ, CLASSIC)}
    if not by[PQ] or not by[CLASSIC]:
        return ""
    other = {PQ: CLASSIC, CLASSIC: PQ}[recovery_class(recs) or PQ]
    return (f"age refuses to mix post-quantum and classic keys in one file (post-quantum: {', '.join(by[PQ])}; classic: "
            f"{', '.join(by[CLASSIC])}). To change: {', '.join(by[other])} (a device key: brain vault device init --rotate "
            f"on its machine, then declare it), or every classic key together: {PQ_MOVE}")


def recovery_class(recs: list[Recipient]) -> str:
    """The class of the recovery keys; '' without one, or when they differ."""
    found = {key_class(r.age) for r in recs if r.kind == "recovery" and r.age}
    return found.pop() if len(found) == 1 else ""


def vault_class(recs: list[Recipient]) -> str:
    """The class a new key must have to seal beside the others: the recovery keys', else the one every key has; ''
    when nothing says (no age key declared yet)."""
    found = {key_class(r.age) for r in recs if r.age}
    return recovery_class(recs) or (found.pop() if len(found) == 1 else "")


def _block(cfg: config.Config) -> dict:
    b = cfg.data.get("vault")
    return b if isinstance(b, dict) else {}


def private_material(text: str) -> bool:
    return bool(PRIVATE.search(text or ""))


def recipients(cfg: config.Config) -> tuple[dict[str, Recipient], list[str]]:
    """The declared recipients, and what is wrong with them (a private key among them first of all)."""
    block = _block(cfg)
    errors: list[str] = []
    if private_material(json.dumps(block)):
        errors.append("vault: holds private key material: only public keys enter config.json (remove it, and treat "
                      "that key as exposed)")
    unknown = set(block) - VAULT_KEYS
    if unknown:
        errors.append(f"vault: unknown key(s) {', '.join(sorted(unknown))} (known: {', '.join(sorted(VAULT_KEYS))})")
    out: dict[str, Recipient] = {}
    for name, d in (block.get("recipients") or {}).items():
        where = f"vault.recipients.{name}"
        if not NAME.match(str(name)) or not isinstance(d, dict):
            errors.append(f"{where}: a kebab-case name and a mapping")
            continue
        if set(d) - RECIPIENT_KEYS:
            errors.append(f"{where}: unknown key(s) {', '.join(sorted(set(d) - RECIPIENT_KEYS))}")
        r = Recipient(name, str(d.get("kind") or ""), str(d.get("age") or ""), str(d.get("gpg") or ""),
                      str(d.get("host") or ""), list(d.get("classes") or []), str(d.get("why") or ""))
        errors += [f"{where}: {e}" for e in _recipient_errors(r, cfg.root)]
        out[name] = r
    if (block.get("min_recipients") or MIN_RECIPIENTS) < MIN_RECIPIENTS:
        errors.append(f"vault.min_recipients: {MIN_RECIPIENTS} at least (a device key and the recovery key)")
    for tid, names in (block.get("tenants") or {}).items():
        if not classes.TENANT_ID.match(str(tid)):
            errors.append(f"vault.tenants.{tid}: a kebab-case tenant id")
        for n in names or []:
            if n not in out:
                errors.append(f"vault.tenants.{tid}: unknown recipient {n}")
    return out, errors


def _recipient_errors(r: Recipient, root: Path) -> list[str]:
    errs = []
    if r.kind not in KINDS:
        errs.append(f"kind is one of {', '.join(KINDS)}")
    if not r.age and not r.gpg:
        errs.append("an age recipient or a gpg public key file")
    if r.age and not (AGE_KEY.match(r.age) or SSH_KEY.match(r.age)):
        errs.append("age is an age1... or ssh-ed25519/ssh-rsa public recipient")
    if r.gpg:
        f = root / r.gpg
        if not f.is_file():
            errs.append(f"gpg: {r.gpg} not found")
        else:
            text = f.read_text(encoding="utf-8", errors="replace")
            if private_material(text):
                errs.append(f"gpg: {r.gpg} holds a private key: remove it, and treat that key as exposed")
            elif PGP_PUBLIC not in text:
                errs.append(f"gpg: {r.gpg} is not an armored public key")
    bad = [c for c in r.classes if not classes.class_ok(c)]
    if bad:
        errs.append(f"classes: unknown {', '.join(map(str, bad))}")
    return errs


def check(root: Path | None = None, cfg: config.Config | None = None) -> list[str]:
    """What brain check --all refuses in the vault block: a private key, a malformed recipient, an unknown name."""
    cfg = cfg or config.load(root)
    if "vault" not in cfg.data:
        return []
    if not isinstance(cfg.data["vault"], dict):
        return ["vault: a mapping (adapter, min_recipients, recipients, tenants)"]
    _, errors = recipients(cfg)
    try:
        nodes = classes.scope_nodes(cfg)
    except classes.ClassError as exc:
        return errors + [str(exc)]
    from . import rotation  # it builds on this module: imported when used
    errors += rotation.mixes(cfg)
    recs = (_block(cfg).get("recipients") or {})
    for node, d in nodes.items():
        for n in ((d.get("vault") or {}) if isinstance(d.get("vault"), dict) else {}).get("recipients") or []:
            if n not in recs:
                errors.append(f"scopes {node}: vault.recipients names an unknown recipient {n}")
    return errors


def min_recipients(cfg: config.Config) -> int:
    return max(MIN_RECIPIENTS, int(_block(cfg).get("min_recipients") or MIN_RECIPIENTS))


def for_store(cfg: config.Config, store: classes.Store) -> list[Recipient]:
    """The recipients a store is sealed to: its tenant's, or the root's plus those of its scope chain."""
    if store.kind in ("resident", "secret"):
        raise VaultError(f"store {store.name} is {store.kind}: it never leaves the machine, even sealed")
    recs, _ = recipients(cfg)
    tenants = _block(cfg).get("tenants") or {}
    if store.kind == "tenant":
        return [recs[n] for n in tenants.get(store.cls[len(classes.TENANT):]) or [] if n in recs]
    try:
        nodes = classes.scope_nodes(cfg)
    except classes.ClassError as exc:   # a scoped recipient unread would count as the root's: nothing is sealed
        raise VaultError(str(exc)) from None

    def node_recipients(d: dict) -> list[str]:
        v = d.get("vault") if isinstance(d.get("vault"), dict) else {}
        return [str(n) for n in v.get("recipients") or []]

    scoped = {n for d in nodes.values() for n in node_recipients(d)}
    tenant_only = {n for ns in tenants.values() for n in ns or []}
    names = [n for n, r in recs.items() if n not in scoped and n not in tenant_only
             and (not r.classes or store.cls in r.classes)]
    for node in classes.scope_chain(cfg, store.project or classes.own_project(cfg), nodes):
        names += [n for n in node_recipients(nodes.get(node) or {}) if n in recs and n not in names]
    return [recs[n] for n in names]


def pick(cfg: config.Config, recs: list[Recipient], name: str | None = None,
         found: dict[str, Adapter] | None = None) -> Adapter:
    """The adapter that can seal to every recipient: the one asked, else config's, else age, else gpg. age with keys of
    both classes is a refusal that names them (:func:`mix`), never a silent fall back to gpg."""
    found = found if found is not None else adapters()
    pref = _block(cfg).get("adapter")
    order = [name] if name else ([pref] if pref in ADAPTERS else []) + [a for a in ADAPTERS if a != pref]
    why = []
    for a in order:
        ad = found.get(a)
        if ad is None or not ad.found():
            why.append(f"{a} not found")
            continue
        lacking = [r.name for r in recs if not r.key(a, cfg.root)]
        if lacking:
            why.append(f"{a}: no {a} key for {', '.join(lacking)}")
            continue
        if a == "age" and mix(recs):
            raise VaultError(mix(recs))
        return ad
    raise VaultError("no adapter can seal to every recipient (" + "; ".join(why) + ")")


# --- state ---
def state_file() -> Path:
    return vault_dir() / "state.json"


STATE_V = 1   # truth-local (brain.stateio); written from 0.2.6, read as 1 when absent
DEVICE_V = 1  # device.json (brain.stateio): public facts; written from 0.3.1, read as 1 when absent
# the keys of device.json this engine writes; a rotation keeps the others (a newer brain's, same v) as they are
DEVICE_KEYS = frozenset({"name", "adapter", "keystore", "created", "public", "declare", "key_file", "previous",
                         "rotated"})


def _state_shape(data: dict) -> str:
    bad = sorted(k for k in ("canary", "drill", "seals") if not isinstance(data.get(k, {}), dict))
    return f"{', '.join(bad)} not an object" if bad else ""


def _state(write: bool = False) -> stateio.State:
    return stateio.load(state_file(), known=STATE_V, check=_state_shape, aside=write)


def load_state(write: bool = False) -> dict:
    """The canaries, drills and seals on record. ``write``: the caller will save it, so a state this engine must not
    write (a newer brain's) is refused here, before any work (VaultError)."""
    st = _state(write)
    if write and not st.writable:
        raise VaultError(st.refusal())
    data = st.data
    for k in ("canary", "drill", "seals"):
        data.setdefault(k, {})
    legacy = {n: d for n, d in data["drill"].items() if isinstance(d, str)}
    if legacy:  # a drill recorded by name only: tied once, for good, to the key its canary held then
        for n, at in legacy.items():
            data["drill"][n] = {"at": at, "fingerprint": (data["canary"].get(n) or {}).get("fingerprint", "")}
        if st.writable:   # with a backup first (brain.stateio): the migration is one way
            stateio.save(st, data, indent=2)
    return data


def drilled_at(st: dict, name: str, fingerprint: str) -> str:
    """When this key (not merely this name) was last drilled: '' for a key replaced since."""
    d = st["drill"].get(name)
    return d.get("at", "") if isinstance(d, dict) and d.get("fingerprint") == fingerprint else ""


def proven_canary(st: dict, name: str, fingerprint: str) -> dict:
    """The canary of this key: {} when the one on record was sealed to a key replaced since."""
    c = st["canary"].get(name) or {}
    return c if c.get("fingerprint") == fingerprint else {}


def save_state(st: dict) -> None:
    try:
        stateio.save(_state(write=True), st, indent=2)
    except stateio.StateError as exc:
        raise VaultError(str(exc)) from None


def device_file() -> Path:
    return vault_dir() / "device.json"


def _device_state(write: bool = False) -> stateio.State:
    return stateio.load(device_file(), known=DEVICE_V, aside=write)


def device() -> dict:
    """This machine's device key, public facts only ({} without one): name, adapter, public, keystore, created.
    Read through brain.stateio: a newer brain's file is read as it is, an unreadable one as none (never moved here)."""
    st = _device_state()
    return st.data if st.status in ("ok", "newer") else {}


def _refuse_newer_device() -> None:
    """VaultError when a newer brain wrote device.json (or it cannot be read at all): before the keystore is touched.
    An unreadable one is no refusal: the write sets it aside."""
    st = _device_state()
    if st.refused:
        raise VaultError(st.refusal())


def save_device(facts: dict, st: stateio.State | None = None) -> None:
    """device.json written through brain.stateio (``v`` 1, a backup, an atomic write; the keys it does not know kept
    when ``facts`` came from :func:`device`, or from a rotation, which carries them over); VaultError when a newer
    brain wrote it."""
    try:
        stateio.save(st or _device_state(write=True), facts, indent=2, sort_keys=False)
    except stateio.StateError as exc:
        raise VaultError(str(exc)) from None


def keystore_key(cfg: config.Config) -> str:
    """The keystore entry of this machine's device key: device, or device-<tenant> for a hosted team's brain."""
    ident = cfg.data.get("identity") if isinstance(cfg.data.get("identity"), dict) else {}
    return f"device-{ident['tenant']}" if ident.get("tenant") else "device"


def machine_keystore() -> keystore.Backend | None:
    """The keystore of this machine's device key: the one device.json says it was created in, else the one the brain
    chooses for a new key (brain.keystore.choose); None when this machine has none."""
    return keystore.backend(device().get("keystore"))


def _read(ks: keystore.Backend, key: str) -> str | None:
    """A key of the keystore, None when it holds none; VaultError when it is there but does not open."""
    try:
        return ks.get(key)
    except keystore.KeystoreError as exc:
        raise VaultError(str(exc)) from None


def _keystore_or_refuse() -> keystore.Backend:
    try:
        ks = machine_keystore()
    except keystore.KeystoreError as exc:
        raise VaultError(str(exc)) from None
    if ks is None:
        raise VaultError(keystore.none_here())
    return ks


def host_name() -> str:
    return re.sub(r"[^a-z0-9-]+", "-", socket.gethostname().lower()).strip("-") or "device"


# --- seal and open ---
def store(cfg: config.Config, name: str) -> classes.Store:
    declared, _ = classes.stores(cfg)
    for s in declared:
        if s.name == name:
            return s
    raise VaultError(f"no store {name} in config.json's classes.stores (brain classes lists them)")


def sources(cfg: config.Config, s: classes.Store) -> list[tuple[Path, str]]:
    """(path, name in the archive) of a store's content: its machine folders and files, and its tracked files."""
    out = []
    for m in s.machine:
        p = classes.expand(m)
        if p.exists():
            out.append((p, p.name))
    if s.globs:
        by, _ = classes.classify(classes.stores(cfg)[0], classes.tracked(cfg.root))
        out += [(cfg.root / f, f) for f in by.get(s.name, [])]
    return out


def _reset(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""      # no user name in what leaves the machine
    return info


def pack(items: list[tuple[Path, str]], dst: Path) -> tuple[int, int]:
    """A tar.gz of the items in a stable order: (files, bytes before compression)."""
    count = size = 0
    with tarfile.open(dst, "w:gz") as tar:
        for path, arc in sorted(items, key=lambda x: x[1]):
            walk = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
            for f in walk:
                name = arc if f == path else f"{arc}/{f.relative_to(path).as_posix()}"
                tar.add(f, arcname=name, recursive=False, filter=_reset)
                count, size = count + 1, size + f.stat().st_size
    return count, size


def _sha256(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def seal(cfg: config.Config, name: str, items: list[Path] | None = None, out: Path | None = None,
         adapter: str | None = None, now: datetime | None = None, found: dict[str, Adapter] | None = None) -> dict:
    """Seal a store (its declared content, or the given paths) to its recipients; the manifest written beside the
    sealed file. Unattended: public keys only."""
    s = store(cfg, name)
    recs = for_store(cfg, s)
    need = min_recipients(cfg)
    load_state(write=True)   # refused before sealing anything when the record cannot be written
    if len(recs) < need:
        raise VaultError(f"store {s.name} would be sealed to {len(recs)} recipient(s): every sealed store needs "
                         f"{need} at least, a device key and the recovery key (brain vault status)")
    ad = pick(cfg, recs, adapter, found)
    pairs = [(p, p.name) for p in items] if items else sources(cfg, s)
    pairs = [(p, a) for p, a in pairs if p.exists()]
    if not pairs:
        raise VaultError(f"store {s.name}: nothing to seal")
    t = _now(now)
    out = out or vault_dir() / "sealed" / s.name / f"{s.name}-{t:%Y%m%dT%H%M%SZ}.tar.gz{ad.suffix}"
    out.parent.mkdir(parents=True, exist_ok=True)
    with _private_dir("s") as tmp:
        payload = tmp / "payload.tar.gz"
        files, size = pack(pairs, payload)
        part = out.with_name(out.name + ".part")
        ad.seal(payload, part, [r.key(ad.name, cfg.root) for r in recs])
        os.replace(part, out)
    manifest = {"v": 1, "store": s.name, "class": s.cls, "adapter": ad.name, "created": _iso(t),
                "recipients": [{"name": r.name, "kind": r.kind, "fingerprint": r.fingerprint(cfg.root)} for r in recs],
                "files": files, "bytes_in": size, "bytes": out.stat().st_size, "sha256": _sha256(out),
                "file": out.name}
    out.with_name(out.name + ".json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    st = load_state()
    st["seals"][s.name] = {"at": _iso(t), "file": str(out), "recipients": [r.name for r in recs]}
    save_state(st)
    return manifest


def adapter_of(path: Path, found: dict[str, Adapter] | None = None) -> Adapter:
    found = found if found is not None else adapters()
    for ad in found.values():
        if path.name.endswith(ad.suffix):
            if not ad.found():
                raise VaultError(f"{ad.name} {NOT_ON_PATH}; it opens {path.name}")
            return ad
    raise VaultError(f"{path.name}: neither .age nor .gpg")


def device_value(cfg: config.Config) -> str:
    ks = _keystore_or_refuse()
    value = _read(ks, keystore_key(cfg))
    if not value and device().get("public"):   # device.json's key: lost, or behind a keyring nobody has unlocked
        raise VaultError(f"the device key {device().get('name')} is not in the keystore ({ks.name}), or its keyring is "
                         "locked: docs/vault.md, « A lost or exposed key »")
    if not value:
        raise VaultError(f"no device key in the keystore ({ks.name}): brain vault device init, in your own terminal")
    return value


def _safe_extract(archive: Path, dst: Path) -> int:
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        base = dst.resolve()
        for m in members:
            target = (dst / m.name).resolve()
            if m.issym() or m.islnk() or not (target == base or base in target.parents):
                raise VaultError(f"refused: {m.name} would land outside {dst}")
        if hasattr(tarfile, "data_filter"):
            tar.extractall(dst, filter="data")
        else:  # Python before the extraction filters
            tar.extractall(dst)
    return len(members)


def open_sealed(cfg: config.Config, sealed: Path, out: Path, identity: str = "device",
                found: dict[str, Adapter] | None = None) -> dict:
    """Open a sealed file into ``out`` (a folder for an archive): with the device key, a key file, or ``-`` (the key
    typed or pasted, hidden: ``ask_key``). The CLI refuses it in an agent session."""
    ad = adapter_of(sealed, found)
    out.mkdir(parents=True, exist_ok=True)
    with _private_dir("o") as tmp:
        plain = tmp / "plain"
        _open_with(ad, sealed, plain, _keys(cfg, ad, identity))
        stem = sealed.name[:-len(ad.suffix)]
        if stem.endswith(".tar.gz"):
            n = _safe_extract(plain, out)
        else:
            shutil.copyfile(plain, out / stem)
            n = 1
    return {"file": str(sealed), "out": str(out), "entries": n}


def _keys(cfg: config.Config, ad: Adapter, identity: str) -> list[tuple[str, str]]:
    """What may open a sealed file: ``device`` (this machine's key, then its previous one mid-rotation), ``-`` (the
    owner's key, asked once, hidden; gpg reads its block itself) or a key file."""
    if identity == "-":
        return [("ident", ask_key())] if ad.name == "age" else [("prompt", "")]
    if identity != "device":
        return [("file", identity)]
    keys = [("ident", device_value(cfg))]
    try:
        prev = _read(_keystore_or_refuse(), previous_key(cfg))
    except VaultError:     # it opens no more: the current key still does its work, and brain vault status names it
        prev = None
    if prev:
        keys.append(("ident", prev))
    return keys


def device_opens(cfg: config.Config, ad: Adapter, recs: list[Recipient]) -> str | None:
    """This machine's current device key when it is one of ``recs``: what proves, before an old copy is replaced, that
    the new one opens. None when this machine is not among them."""
    dev = device()
    if dev.get("adapter") != ad.name or not dev.get("public"):
        return None
    mine = next((r for r in recs if r.name == dev.get("name") and r.key(ad.name, cfg.root)), None)
    if mine is None or ad.public_id(mine.key(ad.name, cfg.root)) != dev["public"]:
        return None
    return device_value(cfg)


def _open_with(ad: Adapter, src: Path, dst: Path, keys: list[tuple[str, str]]) -> None:
    last: VaultError | None = None
    for how, value in keys:
        dst.unlink(missing_ok=True)     # nothing of a failed attempt is kept
        try:
            if how == "file":
                ad.open(src, dst, ident_file=Path(value))
            elif how == "prompt":
                ad.open(src, dst)
            else:
                ad.open(src, dst, ident=value)
            return
        except VaultError as exc:
            last = exc
    raise last or VaultError("no key to open it with")


# --- the device key, the recipients ---
def previous_key(cfg: config.Config) -> str:
    """The keystore entry that keeps the replaced device key during a rotation, until the sealed files are re-sealed."""
    return keystore_key(cfg) + "-previous"


def device_init(cfg: config.Config, name: str | None = None, adapter: str | None = None, now: datetime | None = None,
                found: dict[str, Adapter] | None = None, rotate: bool = False, pq: bool | None = None) -> dict:
    """Create this machine's device key straight into the keystore; return its public facts only. ``rotate``
    replaces an existing key: the old one moves to ``previous_key`` (still opening what was sealed to it) until
    ``forget_previous``, once config.json declares the new key and ``reseal`` has run. An age key is of the class of
    the vault's other keys, whatever this machine's age makes by default, or of the one asked (``pq``)."""
    _refuse_newer_device()
    found = found if found is not None else adapters()
    if rotate:
        _heal_cut_rotation(cfg, found)
    ks, current = _device_slot(cfg, rotate)
    old = device() if rotate else {}
    if rotate and name and old.get("name") and name != old["name"]:
        raise VaultError(f"a rotation keeps the name {old['name']}: the old name would stay declared, a key nobody "
                         "holds")
    name = name or old.get("name") or host_name()
    if not NAME.match(name):
        raise VaultError(f"{name!r}: a kebab-case name")
    ad = _first_found(found, adapter)
    if pq is None and ad.name == "age":
        cls = vault_class([r for r in recipients(cfg)[0].values() if r.name != name or r.kind == "recovery"])
        pq = cls == PQ if cls else None
    value, public = ad.keygen(f"device {name}", pq=pq)
    t = _iso(_now(now))
    facts = {"name": name, "adapter": ad.name, "keystore": ks.name, "created": t,
             **_public_facts(ad, name, public, old if rotate else None)}     # before the keystore is touched
    if rotate:
        facts["previous"] = {k: old[k] for k in ("adapter", "public", "created", "key_file") if old.get(k)}
        facts["rotated"] = t
        facts.update({k: v for k, v in old.items() if k not in DEVICE_KEYS})   # a newer brain's keys go on
    try:
        if rotate:
            _keep(ks, previous_key(cfg), current, "the previous key")
        _keep(ks, keystore_key(cfg), value, "the device key")
        save_device(facts)   # an unreadable device.json is set aside here, once the keystore holds the new key
    except (OSError, VaultError, keystore.KeystoreError) as exc:
        left = "the keystore is as it was" if _undo(ks, cfg, current) else (
            f"the keystore could not be put back; the key it held is still there, as {keystore_key(cfg)} or "
            f"{previous_key(cfg)}: run it again once the keystore answers")
        raise VaultError(f"device init stopped ({exc}): {left}") from None
    except BaseException:
        _undo(ks, cfg, current)
        raise
    finally:
        value = current = None
    return facts


def _heal_cut_rotation(cfg: config.Config, found: dict[str, Adapter]) -> None:
    """A rotation killed between the keystore's writes and device.json's (a power cut: no exception to undo it): the
    keystore holds a previous key device.json knows nothing of. When that key is the one device.json declares, it goes
    back to its place and the new one is dropped, unless config.json declares it (an old device.json put back)."""
    ks, dev, ad = _keystore_or_refuse(), device(), found.get("age")
    prev = _read(ks, previous_key(cfg))
    if not prev or not dev.get("public") or dev.get("previous") or dev.get("adapter") != "age" or not ad or not ad.found():
        return
    current = _read(ks, keystore_key(cfg))
    declared = {r.age for r in recipients(cfg)[0].values()}
    if ad.derive(prev) == dev["public"] and (not current or current == prev or ad.derive(current) not in declared):
        _keep(ks, keystore_key(cfg), prev, "the device key")
        ks.delete(previous_key(cfg))


def _undo(ks: keystore.Backend, cfg: config.Config, current: str | None) -> bool:
    """A device init cut short: the keystore as it was (the old key back, no previous one; no key for a first one),
    and whether it is: the previous entry goes only once the old key is back in its place."""
    key = keystore_key(cfg)
    try:
        if current:
            if not _holds(ks, key, current):     # still in its place when its replacement was refused
                ks.set(key, current)
            ks.delete(previous_key(cfg))
        else:
            ks.delete(key)
    except (keystore.KeystoreError, OSError):
        return False
    return True


def _holds(ks: keystore.Backend, key: str, value: str) -> bool:
    try:
        return ks.get(key) == value
    except keystore.KeystoreError:
        return False


def _write_atomic(path: Path, text: str) -> None:
    stateio.write_atomic(path, text)


def flush(path: Path) -> None:
    """A file another program wrote, on the disk for good before it replaces the only old copy (a power cut)."""
    with path.open("rb+") as fh:
        os.fsync(fh.fileno())


def _first_found(found: dict[str, Adapter], adapter: str | None) -> Adapter:
    order = [adapter] if adapter else list(ADAPTERS)
    ad = next((found[a] for a in order if a in found and found[a].found()), None)
    if ad is None:
        raise VaultError(f"{' or '.join(order)} not found: install age (or use gpg) first")
    return ad


def _device_slot(cfg: config.Config, rotate: bool) -> tuple[keystore.Backend, str | None]:
    """The keystore, and the device key a rotation replaces; refused when there is one and no rotation, one that does
    not open, none to rotate, or an unfinished rotation."""
    ks = _keystore_or_refuse()
    key = keystore_key(cfg)
    current = _read(ks, key)
    if current and not rotate:
        raise VaultError(f"this machine already has a device key ({ks.name}: {keystore.SERVICE}/{key}): brain vault "
                         "device init --rotate replaces it")
    if rotate and not current:
        raise VaultError("no device key to rotate on this machine: brain vault device init")
    if not current and device().get("public") and ks.unsure(key):
        raise VaultError(f"{device_file()} names a device key the keystore ({ks.name}) does not show: it may be behind "
                         "a locked keyring, and a new key would replace it. Unlock it, then run this again; once you "
                         "give that key up, delete that file first")
    if rotate and _read(ks, previous_key(cfg)):
        raise VaultError("the last rotation is not finished: declare the new key, brain vault reseal --apply, then "
                         "brain vault device forget-previous")
    return ks, current


def _keep(ks: keystore.Backend, key: str, value: str, what: str) -> None:
    ks.set(key, value)
    if ks.get(key) != value:
        raise VaultError(f"the keystore ({ks.name}) did not keep {what}")


def _public_facts(ad: Adapter, name: str, public: str, old: dict | None) -> dict:
    """The public half of a new device key and the line that declares it (``--replace`` for a rotation, ``old``)."""
    replace = " --replace" if old is not None else ""
    if ad.name == "age":
        return {"public": public, "declare": f"brain vault recipient add {name} --kind device --age {public} "
                                             f"--host {name}{replace} --write"}
    kf = vault_dir() / "keys" / f"{name}.asc"
    kf.parent.mkdir(parents=True, exist_ok=True)
    if old is not None and old.get("key_file") == str(kf) and kf.is_file():
        os.replace(kf, kf.with_name(f"{name}-previous.asc"))
        old["key_file"] = str(kf.with_name(f"{name}-previous.asc"))
    kf.write_text(public, encoding="utf-8")
    return {"public": ad.public_id(str(kf)), "key_file": str(kf),
            "declare": f"brain vault recipient add {name} --kind device --gpg {kf} --host {name}{replace} --write"}


def recipient_add(cfg: config.Config, name: str, kind: str, age: str = "", gpg: str = "", host: str = "",
                  write: bool = False, replace: bool = False) -> tuple[dict, bool]:
    """Declare a public recipient in config.json (a plan, or --write); refuses any private key, and a key another
    name already holds (one key counted twice would pass the two-recipient floor alone). A declared name takes a new
    key only with ``replace`` (a rotation): its kind stays, its classes, why and host are kept, and the sealed files
    then wait on ``reseal``; the old key's canary and drill no longer count (``proven_canary``, ``drilled_at``)."""
    if not cfg.file:
        raise VaultError("no config.json to declare a recipient in")
    if private_material(age) or (gpg and Path(gpg).is_file() and private_material(
            Path(gpg).read_text(encoding="utf-8", errors="replace"))):
        raise VaultError("that is a private key: only a public recipient is declared (treat the key as exposed if it "
                         "was copied anywhere)")
    if not NAME.match(name):
        raise VaultError(f"{name!r}: a kebab-case name")
    old = (_block(cfg).get("recipients") or {}).get(name)
    _replace_rules(name, kind, old, replace)
    entry: dict = {"kind": kind, **{k: v for k, v in (old or {}).items() if k in ("host", "classes", "why")}}
    if age:
        entry["age"] = age.strip()
    if gpg:
        src = Path(gpg).expanduser()
        try:
            rel = src.resolve().relative_to(cfg.root.resolve()).as_posix()
        except ValueError:
            rel = f"vault/keys/{name}.asc"
        entry["gpg"] = rel
    if host:
        entry["host"] = host
    probe = Recipient(name, kind, entry.get("age", ""), "", host)
    errs = [e for e in _recipient_errors(probe, cfg.root) if not (gpg and e.startswith("an age recipient"))]
    if gpg:
        src = Path(gpg).expanduser()
        text = src.read_text(encoding="utf-8", errors="replace") if src.is_file() else ""
        if PGP_PUBLIC not in text:
            errs.append(f"gpg: {gpg} is not an armored public key")
    if errs:
        raise VaultError(f"recipient {name}: " + "; ".join(errs))
    _distinct_key(cfg, name, entry.get("age", ""), Path(gpg).expanduser() if gpg else None)
    _one_class(cfg, name, entry)
    if not write:
        return entry, False
    if gpg:  # a rotation lands on the same path: the file is copied whenever it differs, never kept as it was
        src, dst = Path(gpg).expanduser(), cfg.root / entry["gpg"]
        if not dst.is_file() or (src.resolve() != dst.resolve() and src.read_bytes() != dst.read_bytes()):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    data = json.loads(cfg.file.read_text(encoding="utf-8"))
    data.setdefault("vault", {}).setdefault("recipients", {})[name] = entry
    cfg.file.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return entry, True


def _replace_rules(name: str, kind: str, old: dict | None, replace: bool) -> None:
    if old is not None and not replace:
        raise VaultError(f"{name} is declared already: --replace gives it this key (a rotation), then brain vault "
                         "reseal")
    if replace and old is None:
        raise VaultError(f"{name} is not declared: nothing to replace (declare it without --replace)")
    if replace and old.get("kind") != kind:
        raise VaultError(f"{name} is a {old.get('kind')} key: a rotation keeps its kind (recipient remove, then add "
                         "it under the new one)")


def _one_class(cfg: config.Config, name: str, entry: dict) -> None:
    """Refused: a key that would leave a store with keys of both classes, which no seal would pass any more."""
    from . import rotation  # it builds on this module: imported when used
    data = json.loads(json.dumps(cfg.data))
    data.setdefault("vault", {}).setdefault("recipients", {})[name] = entry
    before = set(rotation.mixes(cfg))
    if before:   # mixed already: each change towards one class passes, the seals refuse until it is done
        return
    after = rotation.mixes(config.Config(cfg.file, cfg.root, data))
    if after:
        raise VaultError(f"{name}'s key is {key_class(entry.get('age', ''))}, and every seal would stop: {after[0]}")


def _distinct_key(cfg: config.Config, name: str, age: str, gpg: Path | None) -> None:
    h = hashlib.sha256(age.encode())
    if gpg is not None and gpg.is_file():
        h.update(gpg.read_bytes())
    fp = h.hexdigest()[:16]
    recs, _ = recipients(cfg)
    same = [n for n, r in recs.items() if n != name and r.fingerprint(cfg.root) == fp]
    if same:
        raise VaultError(f"{', '.join(same)} already holds this key: each recipient is a key of its own")


# --- the canary and the drill ---
def canary_hours(cfg: config.Config) -> int:
    """How old a canary may be before ``brain health vault`` fails: config.json ``vault.canary_hours``, else 26."""
    return int(_block(cfg).get("canary_hours") or CANARY_HOURS)


def last_slot(t: datetime, at: str, tz=None) -> datetime:
    """The latest daily time ``at`` (HH:MM, local time, ``tz`` for the tests) at or before ``t``, in UTC."""
    hh, mm = (int(x) for x in at.split(":"))
    local = t.astimezone(tz)
    slot = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return (slot - timedelta(days=1) if slot > local else slot).astimezone(timezone.utc)


def due(cfg: config.Config, at: str, now: datetime | None = None, tz=None) -> str:
    """Why the canary is due ('' when it is not), for a daily run at ``at`` (HH:MM, local): a recipient never sealed to
    its current key, failing, not sealed since the latest ``at`` (the run the machine was off for), or within
    DUE_MARGIN hours of ``canary_hours``; or this machine's device key not having opened its own since that time.
    ``brain vault canary --due HH:MM`` seals only then: the run at ``at`` always seals, a logon trigger catches up
    the day's run the machine was off for, and a second logon the same day seals nothing."""
    t = _now(now)
    slot, hours = last_slot(t, at, tz), canary_hours(cfg)
    recs, errors = recipients(cfg)
    if errors:
        return "; ".join(errors)
    st = load_state()
    dev = device()
    for r in recs.values():
        c = proven_canary(st, r.name, r.fingerprint(cfg.root))   # a canary sealed to a replaced key counts for none
        sealed, opened = _parse(c.get("sealed_at", "")), _parse(c.get("opened_at", ""))
        if c.get("error") or not sealed:
            return f"{r.name}: " + (c["error"] if c.get("error") else "never sealed to its current key")
        if sealed < slot:
            return f"{r.name}: not sealed since {at} (sealed {_age(t - sealed)} ago)"
        if t - sealed > timedelta(hours=hours - DUE_MARGIN):
            return f"{r.name}: sealed {_age(t - sealed)} ago, within {DUE_MARGIN} h of canary_hours ({hours})"
        mine = dev and r.kind == "device" and r.name == dev.get("name")
        if mine and (not opened or opened < slot):
            return f"{r.name}: not opened by this machine's key since {at}"
    return ""


def canary(cfg: config.Config, now: datetime | None = None, found: dict[str, Adapter] | None = None) -> dict:
    """Seal a fresh nonce to each recipient alone, then open what this machine's device key opens; the results in
    state.json. Unattended (the scheduled task's command)."""
    t = _iso(_now(now))
    recs, errors = recipients(cfg)
    if errors:
        raise VaultError("; ".join(errors))
    found = found if found is not None else adapters()
    dev = device()
    st = load_state(write=True)
    cdir = vault_dir() / "canary"
    cdir.mkdir(parents=True, exist_ok=True)
    ident: str | None = None
    before = (dev.get("previous") or {}).get("public")   # config.json still declares it until the new one is merged
    results = {}
    for r in recs.values():
        avail = [a for a in ADAPTERS if r.key(a, cfg.root) and a in found and found[a].found()]
        entry: dict = {"sealed_at": "", "opened_at": "", "error": "", "adapter": avail[0] if avail else "",
                       "fingerprint": r.fingerprint(cfg.root)}
        if not avail:
            entry["error"] = "no adapter found for its keys"
        else:
            ad = found[avail[0]]
            target = cdir / f"{r.name}{ad.suffix}"
            nonce = os.urandom(32)
            try:
                with _private_dir("c") as tmp:
                    (tmp / "nonce").write_bytes(nonce)
                    ad.seal(tmp / "nonce", tmp / "sealed", [r.key(ad.name, cfg.root)])
                    os.replace(tmp / "sealed", target)
                entry.update(sealed_at=t, digest=hashlib.sha256(nonce).hexdigest())
                mine = ad.public_id(r.key(ad.name, cfg.root)) if dev.get("adapter") == ad.name else ""
                if mine and mine in (dev.get("public"), before):
                    if mine == before:
                        key = _read(_keystore_or_refuse(), previous_key(cfg)) or ""
                    else:
                        key = ident = ident or device_value(cfg)
                    with _private_dir("c") as tmp:
                        ad.open(target, tmp / "plain", ident=key)
                        got = hashlib.sha256((tmp / "plain").read_bytes()).hexdigest()
                    if got != entry["digest"]:
                        raise VaultError("the opened canary does not match its digest")
                    entry.update(opened_at=t, opened_by="device")
            except VaultError as exc:
                entry["error"] = str(exc)
        st["canary"][r.name] = entry
        results[r.name] = entry
    for gone in set(st["canary"]) - set(recs):
        del st["canary"][gone]
    save_state(st)
    return results


def drill(cfg: config.Config, name: str, identity: str = "-", now: datetime | None = None,
          found: dict[str, Adapter] | None = None, ident: str | None = None) -> dict:
    """Open a recipient's canary with its key (a key file, or ``-``: typed into the tool; ``ident``: the key its owner
    typed a moment ago, in the same run) and record the proof: the recovery key's yearly drill. The CLI refuses it in
    an agent session."""
    st = load_state(write=True)
    entry = st["canary"].get(name)
    if not entry or not entry.get("digest"):
        raise VaultError(f"no canary for {name}: brain vault canary first")
    ad = (found if found is not None else adapters()).get(entry["adapter"])
    if ad is None or not ad.found():
        raise VaultError(f"{entry['adapter']} {NOT_ON_PATH}")
    target = vault_dir() / "canary" / f"{name}{ad.suffix}"
    with _private_dir("d") as tmp:
        if identity == "-":
            ad.open(target, tmp / "plain", ident=ident)
        else:
            ad.open(target, tmp / "plain", ident_file=Path(identity))
        got = hashlib.sha256((tmp / "plain").read_bytes()).hexdigest()
    if got != entry["digest"]:
        raise VaultError(f"the canary of {name} opened, but does not match its digest")
    t = _iso(_now(now))
    st["drill"][name] = {"at": t, "fingerprint": entry.get("fingerprint", "")}   # the key this canary was sealed to
    save_state(st)
    return {"recipient": name, "drilled_at": t}


# --- status and health ---
def status(cfg: config.Config, found: dict[str, Adapter] | None = None) -> dict:
    from . import rotation  # it builds on this module: imported when used
    found = found if found is not None else adapters()
    recs, errors = recipients(cfg)
    dev = device()
    st = load_state()
    where, facts = _keystore_facts(cfg, dev)
    version = found["age"].version() if "vault" in cfg.data and found["age"].found() else None
    return {"declared": "vault" in cfg.data, "adapters": {a: found[a].found() for a in ADAPTERS},
            "age_version": _dotted(version) if version else "", "key_class": _class_of(list(recs.values())),
            "mixed": rotation.mixes(cfg) if not errors else [],
            "keystore": where.name, "keystore_why": where.why, "device": {**dev, **facts} if dev else None,
            "min_recipients": min_recipients(cfg),
            "recipients": [{"name": r.name, "kind": r.kind, "keys": [a for a in ADAPTERS if r.key(a, cfg.root)],
                            "host": r.host, "fingerprint": r.fingerprint(cfg.root),
                            "canary": proven_canary(st, r.name, r.fingerprint(cfg.root)),
                            "drilled_at": drilled_at(st, r.name, r.fingerprint(cfg.root))}
                           for r in recs.values()],
            "seals": st["seals"], "stale": rotation.stale_seals(cfg) if not errors else [], "errors": errors}


def _keystore_facts(cfg: config.Config, dev: dict) -> tuple[keystore.Choice, dict]:
    """The keystore this machine uses and why, and what it says of the device key (``dev``, device.json's facts):
    in_keystore, error (it is there but does not open, or its keystore is not here: not the same as missing) and
    sealed_by (what encrypts it, when the keystore has several ways); previous_error, the same of a rotation's previous
    key."""
    facts = {"in_keystore": False, "error": "", "sealed_by": "", "previous_error": ""}
    try:
        where = keystore.choose(dev.get("keystore"))
        ks = keystore.backend(dev.get("keystore"))
    except keystore.KeystoreError as exc:
        return keystore.Choice(None, str(exc)), {**facts, "error": str(exc)}
    if ks is None:
        return where, facts
    if dev:
        try:
            facts["sealed_by"] = ks.sealed_by(keystore_key(cfg))
            facts["in_keystore"] = bool(ks.get(keystore_key(cfg)))
        except keystore.KeystoreError as exc:
            facts["error"] = str(exc)
        try:
            ks.get(previous_key(cfg))
        except keystore.KeystoreError as exc:
            facts["previous_error"] = str(exc) if not facts["error"] else ""   # said once
    return where, facts


def _class_of(recs: list[Recipient]) -> str:
    """The class of the vault's age keys: classic, post-quantum, mixed, or '' without one."""
    found = {key_class(r.age) for r in recs if r.age}
    return "mixed" if len(found) > 1 else found.pop() if found else ""


def pq_warning(s: dict) -> str:
    """What breaks next on this machine between its age and the vault's key class ('' when nothing does): age 1.4
    makes post-quantum keys by default, which no seal of a classic vault takes; an age before 1.3 cannot seal to, or
    open with, a post-quantum key."""
    v = tuple(int(x) for x in s["age_version"].split(".")) if s.get("age_version") else None
    if v is None:
        return ""
    if s["key_class"] == CLASSIC and v >= PQ_DEFAULT_AGE:
        return (f"age {s['age_version']} makes post-quantum keys by default and this vault's keys are classic: one new "
                f"key beside them would stop every seal; move them all together, in your own terminal: {PQ_MOVE}")
    if s["key_class"] in (PQ, "mixed") and v < PQ_AGE:
        return (f"age {s['age_version']} knows no post-quantum key and this vault has them: nothing is sealed or opened "
                f"here until age {_dotted(PQ_AGE)} or later is installed")
    return ""


def keygen_command(s: dict) -> str:
    """The age-keygen that makes a key of the vault's class here: age 1.4's default is post-quantum, older ones'
    classic."""
    v = tuple(int(x) for x in s["age_version"].split(".")) if s.get("age_version") else (0, 0)
    dev = s.get("device") or {}   # a first vault: nothing declared yet, the device key says the class
    cls = s.get("key_class") or (key_class(dev["public"]) if dev.get("adapter") == "age" and dev.get("public") else "")
    if cls == PQ:
        return "age-keygen -pq"
    return "age-keygen -pq=false" if cls == CLASSIC and v >= PQ_DEFAULT_AGE else "age-keygen"


def next_steps(s: dict) -> list[str]:
    """What waits on the owner, in order, with the exact commands (none of them run by an agent)."""
    steps = []
    if not s["adapters"]["age"]:
        steps.append("install age (winget install FiloSottile.age, brew install age, apt install age), or use gpg")
    if not s["device"]:
        steps.append("create this machine's device key, in your own terminal: brain vault device init" if s["keystore"]
                     else f"give this machine a keystore for its device key: {keystore.ways()}; then, in your own "
                          "terminal: brain vault device init")
    elif not any(r["kind"] == "device" and r["name"] == s["device"].get("name") for r in s["recipients"]):
        steps.append(f"declare it: {s['device'].get('declare', 'brain vault recipient add ...')}")
    if not any(r["kind"] == "recovery" for r in s["recipients"]):
        steps.append("create the offline recovery key, in your own terminal, ideally offline: "
                     f"{keygen_command(s)} ; copy the "
                     "AGE-SECRET-KEY-... line on paper (two copies, two places), note the age1... public key, then "
                     "Clear-Host (clear) and close the terminal; declare it: brain vault recipient add recovery "
                     "--kind recovery --age age1... --write")
    if s["recipients"] and not any(r["canary"].get("sealed_at") for r in s["recipients"]):
        steps.append("run the canary once, then schedule it daily (your decision; the runbook gives the task for "
                     "Windows, macOS and Linux): brain vault canary")
    if any(r["kind"] == "recovery" and not r["drilled_at"] for r in s["recipients"]):
        steps.append("drill the recovery key once a year, in your own terminal: brain vault drill recovery")
    return steps + _rotation_steps(s)


def moving(s: dict) -> bool:
    """Whether the move to post-quantum stopped between this machine's new key and config.json's declaration."""
    dev = s["device"] or {}
    return bool(dev.get("previous")) and post_quantum(dev.get("public", "")) and s["key_class"] in (CLASSIC, "mixed")


def _rotation_steps(s: dict) -> list[str]:
    dev, steps = s["device"] or {}, []
    if moving(s):
        steps.append(f"finish the move of every key to post-quantum: {PQ_MOVE} --apply, in your own terminal (the plan "
                     "without --apply says what it waits for); until then the previous key opens what is sealed")
        return steps
    if pq_warning(s) and s["key_class"] == CLASSIC:
        steps.append(f"move every key to post-quantum together, in one sitting: {PQ_MOVE} (the plan), then --apply in "
                     "your own terminal")
    if dev.get("previous"):
        steps.append(f"finish the rotation of {dev.get('name')}: declare the new key ({dev.get('declare')}, a PR), "
                     "brain vault reseal --apply, brain secrets reseal --apply, brain vault canary, then brain vault "
                     "device forget-previous")
    if s.get("stale"):
        steps.append(f"{len(s['stale'])} sealed file(s) are not sealed to their store's current recipients: brain "
                     "vault reseal (the plan), then --apply")
    return steps


def health(cfg: config.Config, now: datetime | None = None, out=None,
           found: dict[str, Adapter] | None = None, named: bool = True) -> int:
    """``brain health vault``: exit 1 when a sealed store could not be opened by two recipients, as far as this
    machine can tell; OFF (exit 0) without a vault block or without any adapter (Lite). Not named (``--all``), a
    brain without a vault block says nothing."""
    if not named and "vault" not in cfg.data:
        return 0
    s = status(cfg, found)
    t = _now(now)
    say = (lambda line: print(line, file=out, flush=True))
    if not s["declared"]:
        say(f"{CHECK} OFF (config.json declares no vault: nothing is sealed yet)")
        return 0
    fails, warns = list(s["errors"]), []
    hours = canary_hours(cfg)
    recs = s["recipients"]
    if len(recs) < s["min_recipients"]:
        fails.append(f"{len(recs)} recipient(s): a sealed store needs {s['min_recipients']} at least")
    if not any(r["kind"] == "recovery" for r in recs):
        warns.append("no recovery recipient")
    elif not s["errors"]:
        from . import rotation  # each store on its own: a key elsewhere does not stand for it
        for problem, fatal in rotation.floors(cfg):
            (fails if fatal else warns).append(problem)
    if not any(s["adapters"].values()):
        say(f"{CHECK} OFF on this machine (neither age nor gpg found: available, off)"
            + (f"; {len(fails)} problem(s): " + "; ".join(fails) if fails else ""))
        return 1 if fails else 0
    dev = s["device"]
    if not dev:
        warns.append("no device key on this machine (brain vault device init)")
    elif dev["error"]:
        fails.append(f"the device key {dev.get('name')} does not open: {dev['error']}")
    elif not dev["in_keystore"]:
        fails.append(f"the device key {dev.get('name')} is missing from the keystore")
    for r in recs:
        c = r["canary"]
        sealed, opened = _parse(c.get("sealed_at", "")), _parse(c.get("opened_at", ""))
        if c.get("error"):
            fails.append(f"canary {r['name']}: {c['error']}")
        elif not sealed:
            fails.append(f"canary {r['name']}: never sealed (brain vault canary)")
        elif t - sealed > timedelta(hours=hours):
            fails.append(f"canary {r['name']}: sealed {_age(t - sealed)} ago (more than {hours} h)")
        mine = dev and r["kind"] == "device" and r["name"] == dev.get("name")
        if mine and sealed and not c.get("error") and (not opened or t - opened > timedelta(hours=hours)):
            fails.append(f"canary {r['name']}: this machine's key has not opened it in {hours} h")
        if r["kind"] == "recovery":
            d = _parse(r["drilled_at"])
            if not d:
                warns.append(f"{r['name']}: never drilled (brain vault drill {r['name']})")
            elif t - d > timedelta(days=DRILL_DAYS):
                warns.append(f"{r['name']}: drilled {_age(t - d)} ago")
    fails += s["mixed"]
    if pq_warning(s):
        warns.append(pq_warning(s))
    revoked = [p for p in s["stale"] if p["gone"]]
    if revoked:  # a removed or replaced key still opens them
        fails.append(f"{len(revoked)} sealed file(s) still open with a key no longer declared (brain vault reseal)")
    if any(p["new"] and not p["gone"] for p in s["stale"]):
        warns.append(f"{sum(1 for p in s['stale'] if p['new'] and not p['gone'])} sealed file(s) a new recipient "
                     "cannot open yet (brain vault reseal)")
    if any(p["why"] for p in s["stale"]):
        warns.append(f"{sum(1 for p in s['stale'] if p['why'])} sealed file(s) of a store config.json does not seal "
                     "any more (brain vault status)")
    if dev and dev.get("previous"):
        warns.append(f"the rotation of {dev.get('name')} is not finished (brain vault status)")
    seals = [f"{k} {_age(t - (_parse(v.get('at', '')) or t))} ago" for k, v in sorted(s["seals"].items())]
    head = f"{len(recs)} recipient(s)" + (f", device {dev['name']} ({dev['adapter']}, {dev['keystore']})" if dev
                                          else "") + (f", last sealed: {', '.join(seals)}" if seals else "")
    if fails:
        say(f"{CHECK} FAIL ({head}): " + "; ".join(fails))
    else:
        say(f"{CHECK} OK ({head})")
    for w in warns:
        say(f"{CHECK} warning: {w}")
    return 1 if fails else 0


def _age(d: timedelta) -> str:
    secs = int(d.total_seconds())
    if secs < 3600:
        return f"{secs // 60} min"
    if secs < 172800:
        return f"{secs // 3600} h"
    return f"{secs // 86400} d"


def _device_lines(dev: dict | None) -> list[str]:
    if not dev:
        return ["device: none on this machine"]
    held = "in the keystore" if dev["in_keystore"] else "its key does NOT open" if dev["error"] else "NOT in the keystore"
    facts = ", ".join(x for x in (dev["adapter"], held, dev["sealed_by"], f"created {dev.get('created', '?')}") if x)
    return [f"device: {dev['name']} ({facts})",
            *([f"error: the device key does not open: {dev['error']}"] if dev["error"] else []),
            *([f"error: the previous device key does not open: {dev['previous_error']}"] if dev["previous_error"]
              else [])]


def render_status(s: dict) -> list[str]:
    lines = ["adapters: " + ", ".join(f"{a} {'found' if ok else 'missing'}" for a, ok in s["adapters"].items())
             + (f" (age {s['age_version']}; the vault's keys are {s['key_class']})" if s["age_version"] and s["key_class"]
                else ""),
             f"keystore: {s['keystore'] or 'none'}" + (f" ({s['keystore_why']})" if s["keystore_why"] else "")]
    dev = s["device"]
    lines += _device_lines(dev)
    lines.append(f"recipients ({len(s['recipients'])}, {s['min_recipients']} at least per sealed store):")
    for r in s["recipients"]:
        c = r["canary"]
        proof = (f"canary sealed {c.get('sealed_at') or 'never'}" + (f", opened {c['opened_at']}" if c.get(
            "opened_at") else "") + (f", error: {c['error']}" if c.get("error") else ""))
        lines.append(f"  {r['name']:<16} {r['kind']:<9} {'+'.join(r['keys']):<8} {r['fingerprint']}  {proof}"
                     + (f"; drilled {r['drilled_at']}" if r["drilled_at"] else ""))
    for name, v in sorted(s["seals"].items()):
        lines.append(f"sealed: {name} at {v.get('at')} to {', '.join(v.get('recipients') or [])}")
    if dev and dev.get("previous"):
        lines.append(f"rotation: {dev['name']} rotated {dev.get('rotated', '?')}; the previous key is kept until "
                     "brain vault device forget-previous")
    for p in s.get("stale") or []:
        lines.append(f"to re-seal: {Path(p['file']).name} ({p['store']})" + (f": {p['why']}" if p["why"] else
                     (f", still opens with {', '.join(p['gone'])}" if p["gone"] else "")
                     + (f", not yet with {', '.join(p['new'])}" if p["new"] else "")))
    lines += [f"error: {e}" for e in [*s["errors"], *s["mixed"]]]
    if pq_warning(s):
        lines.append(f"warning: {pq_warning(s)}")
    steps = next_steps(s)
    if steps:
        lines.append("next (yours):")
        lines += [f"  {i}. {x}" for i, x in enumerate(steps, 1)]
        lines.append(f"the runbook: {RUNBOOK}")
    return lines
