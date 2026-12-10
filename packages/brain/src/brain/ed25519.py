"""Ed25519 (RFC 8032) and the SSH signature format (OpenSSH's PROTOCOL.sshsig), standard library only: the message
lines' signatures (brain.msg, wi-brain-agent-threads).

A machine's signing key is a 32-byte seed kept in its OS keystore (brain.keystore); signing happens here, in memory,
so the private key is never written to a file and no ssh-keygen is needed to sign or to verify. What it writes is an
ordinary SSH signature: ``ssh-keygen -Y verify -n <namespace>`` checks it with the public key alone (the tests do), and
the public key is an ordinary ``ssh-ed25519 AAAA...`` line.

This is the reference algorithm of RFC 8032 § 5.1 in Python integers: correct (the RFC's test vectors are a test) but
not constant-time. A signature is made on the owner's own machine, by their own process, over a message line; a timing
side channel there needs code already running as the owner, which reads the keystore anyway.
"""

from __future__ import annotations

import base64
import hashlib
import struct

P = 2 ** 255 - 19
L = 2 ** 252 + 27742317777372353535851937790883648493
D = -121665 * pow(121666, P - 2, P) % P
SQRT_M1 = pow(2, (P - 1) // 4, P)
KEY_TYPE = "ssh-ed25519"
MAGIC = b"SSHSIG"
HASH = "sha512"
ARMOR_BEGIN = "-----BEGIN SSH SIGNATURE-----"
ARMOR_END = "-----END SSH SIGNATURE-----"


class SigError(ValueError):
    """A key, a signature or an armored block that is not one."""


# --- the curve (RFC 8032 § 5.1, extended coordinates) ---

def _add(a: tuple, b: tuple) -> tuple:
    x1, y1, z1, t1 = a
    x2, y2, z2, t2 = b
    aa = (y1 - x1) * (y2 - x2) % P
    bb = (y1 + x1) * (y2 + x2) % P
    cc = 2 * t1 * t2 * D % P
    dd = 2 * z1 * z2 % P
    e, f, g, h = bb - aa, dd - cc, dd + cc, bb + aa
    return (e * f % P, g * h % P, f * g % P, e * h % P)


def _mul(s: int, pt: tuple) -> tuple:
    q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            q = _add(q, pt)
        pt = _add(pt, pt)
        s >>= 1
    return q


def _equal(a: tuple, b: tuple) -> bool:
    return (a[0] * b[2] - b[0] * a[2]) % P == 0 and (a[1] * b[2] - b[1] * a[2]) % P == 0


def _recover_x(y: int, sign: int) -> int | None:
    if y >= P:
        return None
    x2 = (y * y - 1) * pow(D * y * y + 1, P - 2, P) % P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (P + 3) // 8, P)
    if (x * x - x2) % P:
        x = x * SQRT_M1 % P
    if (x * x - x2) % P:
        return None
    if (x & 1) != sign:
        x = P - x
    return x


_GY = 4 * pow(5, P - 2, P) % P
_GX = _recover_x(_GY, 0)
G = (_GX, _GY, 1, _GX * _GY % P)


def _compress(pt: tuple) -> bytes:
    zinv = pow(pt[2], P - 2, P)
    x, y = pt[0] * zinv % P, pt[1] * zinv % P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decompress(s: bytes) -> tuple | None:
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % P)


def _expand(seed: bytes) -> tuple[int, bytes]:
    if len(seed) != 32:
        raise SigError("an ed25519 seed is 32 bytes")
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(seed: bytes) -> bytes:
    """The 32-byte public key of a 32-byte seed."""
    a, _ = _expand(seed)
    return _compress(_mul(a, G))


def sign(seed: bytes, message: bytes) -> bytes:
    """The 64-byte Ed25519 signature of ``message``."""
    a, prefix = _expand(seed)
    pub = _compress(_mul(a, G))
    r = int.from_bytes(hashlib.sha512(prefix + message).digest(), "little") % L
    rs = _compress(_mul(r, G))
    h = int.from_bytes(hashlib.sha512(rs + pub + message).digest(), "little") % L
    return rs + int.to_bytes((r + h * a) % L, 32, "little")


def verify(public: bytes, message: bytes, signature: bytes) -> bool:
    """Whether ``signature`` is ``public``'s over ``message``."""
    if len(public) != 32 or len(signature) != 64:
        return False
    a = _decompress(public)
    r = _decompress(signature[:32])
    if a is None or r is None:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= L:
        return False
    h = int.from_bytes(hashlib.sha512(signature[:32] + public + message).digest(), "little") % L
    return _equal(_mul(s, G), _add(r, _mul(h, a)))


# --- the SSH formats ---

def _string(b: bytes | str) -> bytes:
    b = b.encode("utf-8") if isinstance(b, str) else b
    return struct.pack(">I", len(b)) + b


def _read_string(buf: bytes, at: int) -> tuple[bytes, int]:
    if at + 4 > len(buf):
        raise SigError("truncated")
    n = struct.unpack(">I", buf[at:at + 4])[0]
    if at + 4 + n > len(buf):
        raise SigError("truncated")
    return buf[at + 4:at + 4 + n], at + 4 + n


def _key_blob(public: bytes) -> bytes:
    return _string(KEY_TYPE) + _string(public)


def public_line(public: bytes, comment: str = "") -> str:
    """The OpenSSH public key line: ``ssh-ed25519 AAAA... [comment]``."""
    line = f"{KEY_TYPE} {base64.b64encode(_key_blob(public)).decode('ascii')}"
    return f"{line} {comment}" if comment else line


def parse_public_line(line: str) -> bytes:
    """The 32-byte key of an ``ssh-ed25519 AAAA...`` line; SigError for any other."""
    parts = (line or "").split()
    if len(parts) < 2 or parts[0] != KEY_TYPE:
        raise SigError("not an ssh-ed25519 public key")
    try:
        blob = base64.b64decode(parts[1], validate=True)
    except ValueError:
        raise SigError("not base64") from None
    kt, at = _read_string(blob, 0)
    key, at = _read_string(blob, at)
    if kt != KEY_TYPE.encode() or len(key) != 32 or at != len(blob):
        raise SigError("not an ssh-ed25519 public key")
    return key


def _signed_data(namespace: str, message: bytes) -> bytes:
    return (MAGIC + _string(namespace) + _string(b"") + _string(HASH)
            + _string(hashlib.sha512(message).digest()))


def sshsig_sign(seed: bytes, namespace: str, message: bytes) -> str:
    """The armored SSH signature (``-----BEGIN SSH SIGNATURE-----``) of ``message`` for ``namespace``, as
    ``ssh-keygen -Y sign -n <namespace>`` writes it."""
    pub = public_key(seed)
    sig = sign(seed, _signed_data(namespace, message))
    blob = (MAGIC + struct.pack(">I", 1) + _string(_key_blob(pub)) + _string(namespace) + _string(b"")
            + _string(HASH) + _string(_string(KEY_TYPE) + _string(sig)))
    b64 = base64.b64encode(blob).decode("ascii")
    return "\n".join([ARMOR_BEGIN, *(b64[i:i + 70] for i in range(0, len(b64), 70)), ARMOR_END])


def sshsig_verify(armored: str, namespace: str, message: bytes, publics: list[bytes]) -> bool:
    """Whether ``armored`` is an SSH signature of ``message`` for ``namespace`` by one of ``publics``."""
    text = (armored or "").strip()
    if not text.startswith(ARMOR_BEGIN) or not text.endswith(ARMOR_END):
        return False
    try:
        blob = base64.b64decode("".join(text[len(ARMOR_BEGIN):-len(ARMOR_END)].split()), validate=True)
        if not blob.startswith(MAGIC) or struct.unpack(">I", blob[6:10])[0] != 1:
            return False
        key_blob, at = _read_string(blob, 10)
        ns, at = _read_string(blob, at)
        _, at = _read_string(blob, at)   # reserved
        hash_alg, at = _read_string(blob, at)
        sig_blob, at = _read_string(blob, at)
        kt, k_at = _read_string(key_blob, 0)
        key, _ = _read_string(key_blob, k_at)
        st, s_at = _read_string(sig_blob, 0)
        sig, _ = _read_string(sig_blob, s_at)
    except (SigError, ValueError, struct.error):
        return False
    if (kt != KEY_TYPE.encode() or st != KEY_TYPE.encode() or ns != namespace.encode() or hash_alg != HASH.encode()
            or key not in publics):
        return False
    return verify(key, _signed_data(namespace, message), sig)
