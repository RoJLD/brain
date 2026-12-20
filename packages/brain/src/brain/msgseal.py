"""The seal of a message's body (docs/messages.md, « Sealing a body » and « Post-quantum keys »): age files, one per
class of key, opened with this machine's message key and checked before they are read. :mod:`brain.msg` builds and
reads the lines; who a body is sealed to is its ``seal_keys``."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets as _secrets
import tempfile
from pathlib import Path

PLAIN_HEAD = "brain.msg/v1 body "
KEY_FILE = "key.json"                # this machine's message keys, public facts only
KEYSTORE_KEY = "stream-msg"          # this machine's age identity: opens the bodies sealed to it
PREVIOUS_KEY = KEYSTORE_KEY + "-previous"   # the one a rotation replaced: it opens what was sealed to it


class MsgError(Exception):
    """A message refused or not readable (exit 1), or a failure under it (``code`` 2)."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


def _age():
    from . import vault
    ad = vault.Age()
    if not ad.found():
        raise MsgError(f"age {vault.NOT_ON_PATH}: a message body is sealed with age", 2)
    return ad


def _tmp() -> Path:
    from . import paths
    d = paths.brain_home() / "stream" / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


PQ_PREFIXES = ("age1pq1", "age1tagpq1")   # age's post-quantum recipients (ML-KEM-768 hybrid, native and tag)
SUM_RE = re.compile(r"^[0-9a-f]{64}$")
SALT_RE = re.compile(rb"^[0-9a-f]{32}$")
PARTS_MAX = 1                              # one more file per key class beyond data's: two classes, one part


def post_quantum(recipient: str) -> bool:
    """Whether an age recipient is post-quantum: age refuses to mix one with classic recipients in one file."""
    return str(recipient or "").startswith(PQ_PREFIXES)


def _seal_one(plain: bytes, keys: dict[str, str], ad) -> str:
    """One age file to ``keys``' recipients (all of one class), base64."""
    from . import vault
    argv = [*ad.cmd, "-e"]
    for k in keys.values():
        argv += ["-r", k]
    try:
        r = vault._run(argv, stdin=plain, timeout=60)   # an age that cannot start or runs out of time: VaultError too
        vault._fail(r, "age: seal a message")
    except vault.VaultError as exc:
        if any(post_quantum(k) for k in keys.values()):
            raise MsgError(f"{exc}: a post-quantum recipient (age1pq1...) needs age 1.3 or later on this machine "
                           "(age --version)", 2) from None
        raise MsgError(str(exc), 2) from None
    return base64.b64encode(r.stdout).decode("ascii")


def _sum(salt: str, body: str) -> str:
    return hashlib.sha256((salt + "\n" + body).encode("utf-8")).hexdigest()


def seal(body: str, msg_id: str, keys: dict[str, str], adapter=None) -> dict:
    """The ``seal`` of a body: age to each key's recipient, the plaintext bound to the message's id.

    age refuses to mix post-quantum and classic recipients in one file, so the keys are sealed by class: ``data``
    holds the first class's file (the classic keys' when there are any), ``parts`` (``[{to, data}]``) the
    post-quantum keys' file when both classes are present; ``to`` names every key. With parts, every copy's plaintext
    head also carries a salt drawn for this message (``brain.msg/v1 body <id> <salt>``) and ``sum`` is
    sha256(salt, newline, body): a reader that opens any copy checks it, so every reader reads the one body the
    signed ``sum`` commits to, and the salt, sealed, keeps the sum from confirming a guessed body. A body sealed to
    both classes is only as safe as its classic copy against a quantum computer, until every key moves to
    post-quantum together. A message of one class keeps the brain.msg/v1 plaintext and no ``sum``."""
    ad = adapter or _age()
    classic = {n: k for n, k in keys.items() if not post_quantum(k)}
    pq = {n: k for n, k in keys.items() if post_quantum(k)}
    groups = [g for g in (classic, pq) if g]
    if not groups:
        raise MsgError("no message key to seal the body to")
    if len(groups) == 1:
        plain = (PLAIN_HEAD + msg_id + "\n" + body).encode("utf-8")
        return {"alg": "age", "to": sorted(keys), "data": _seal_one(plain, groups[0], ad)}
    salt = _secrets.token_hex(16)
    plain = (PLAIN_HEAD + msg_id + " " + salt + "\n" + body).encode("utf-8")
    return {"alg": "age", "to": sorted(keys), "data": _seal_one(plain, groups[0], ad),
            "parts": [{"to": sorted(g), "data": _seal_one(plain, g, ad)} for g in groups[1:]],
            "sum": _sum(salt, body)}


def _blobs(rec: dict, s: dict) -> list[bytes]:
    """The age files of a seal: ``data`` then the well-formed parts' (``PARTS_MAX`` at most: a writer that adds more
    costs no reader an age call each; a malformed part is skipped)."""
    parts = s.get("parts") if isinstance(s.get("parts"), list) else []
    texts = [s["data"]] + [p["data"] for p in parts[:PARTS_MAX]
                           if isinstance(p, dict) and isinstance(p.get("data"), str)]
    out = []
    for i, t in enumerate(texts):
        try:
            out.append(base64.b64decode(t, validate=True))
        except ValueError:
            if i == 0:
                raise MsgError(f"{rec.get('id')}: its seal is not base64") from None
    return out


def key_file() -> Path:
    from . import paths
    return paths.brain_home() / "stream" / KEY_FILE


def key_status() -> dict:
    """This machine's message key, public facts only ({} without one)."""
    try:
        data = json.loads(key_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_keys(*names: str):
    """The keystore of this machine's message keys (the one key.json says they were made in, else the one the brain
    chooses, None without any) and the value of each of ``names`` (None: no such key). A key that is there but does not
    open is a MsgError (2), never « no key »."""
    from . import keystore
    try:
        ks = keystore.backend(key_status().get("keystore"))
        return ks, [ks.get(n) if ks is not None else None for n in names]
    except keystore.KeystoreError as exc:
        raise MsgError(f"this machine's message keys: {exc}", 2) from None


def _identity() -> list[str]:
    current = read_keys(KEYSTORE_KEY)[1]
    try:
        previous = read_keys(PREVIOUS_KEY)[1]
    except MsgError:     # it opens no more (a chip cleared since a rotation): the current key still opens its messages
        previous = []
    return [v for v in (*current, *previous) if v]


def open_body(rec: dict, adapter=None) -> str:
    """The text of a message's body, opened with this machine's message key; MsgError when it cannot be (no key here,
    not sealed to this machine, a plaintext that is not this message's)."""
    s = rec.get("seal")
    if not isinstance(s, dict):
        if isinstance(rec.get("body"), str):   # a writer that did not seal: read, said by the caller
            return rec["body"]
        return ""
    if s.get("alg") != "age" or not isinstance(s.get("data"), str):
        raise MsgError(f"{rec.get('id')}: a seal this engine does not open ({s.get('alg')!r})")
    idents = _identity()
    if not idents:
        raise MsgError("no message key on this machine: brain msg key init, in the owner's own terminal (the headers "
                       "stay readable)")
    ad = adapter or _age()
    from . import vault
    for data in _blobs(rec, s):
        fd, name = tempfile.mkstemp(prefix="m-", suffix=".age", dir=_tmp())
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            for ident in idents:
                try:
                    r = vault._run([*ad.cmd, "-d", "-i", "-", name], stdin=ident + "\n", timeout=60)
                except vault.VaultError as exc:
                    raise MsgError(f"{rec.get('id')}: {exc}", 2) from None
                if r.returncode == 0:
                    return _bound(rec, r.stdout)
        finally:
            Path(name).unlink(missing_ok=True)
    raise MsgError(f"{rec.get('id')}: not sealed to this machine's message key")


def _bound(rec: dict, plain: bytes) -> str:
    """The body of an opened copy, checked: its head names this message; a seal with parts carries a ``sum`` that the
    copy's salt and body must give (:func:`seal`), so every reader reads the same body; a seal with parts and no
    ``sum`` is refused, since nothing ties its copies together."""
    s = rec.get("seal") if isinstance(rec.get("seal"), dict) else {}
    refused = MsgError(f"{rec.get('id')}: the opened body is not this message's: refused unread")
    if not s.get("parts") and "sum" not in s:
        head = (PLAIN_HEAD + str(rec.get("id") or "") + "\n").encode("utf-8")
        if not plain.startswith(head):
            raise refused
        return plain[len(head):].decode("utf-8", "replace")
    if not isinstance(s.get("sum"), str) or not SUM_RE.match(s["sum"]):
        raise MsgError(f"{rec.get('id')}: its seal has parts but no sum binding its copies: refused unread")
    head = (PLAIN_HEAD + str(rec.get("id") or "") + " ").encode("utf-8")
    line, nl, rest = plain.partition(b"\n")
    salt = line[len(head):] if line.startswith(head) else b""
    if not nl or not SALT_RE.match(salt):
        raise refused
    try:
        body = rest.decode("utf-8")
    except UnicodeDecodeError:
        raise refused from None
    if not hmac.compare_digest(_sum(salt.decode("ascii"), body), s["sum"]):
        raise MsgError(f"{rec.get('id')}: this copy of its body is not the one its sum names: refused unread")
    return body
