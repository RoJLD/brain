"""The OS keystore that keeps the vault's device key (wi-brain-vault; spec-brain-vault-heirs-identity §3.3).

One secret per name, readable by this machine's user only, never printed, never logged, never on a command line:

- ``wincred``: Windows' Credential Manager (DPAPI under it), through advapi32 by ctypes, no dependency; persisted on
  this machine only (``CRED_PERSIST_LOCAL_MACHINE``), never roamed with the profile;
- ``keychain``: macOS's ``security``, the value written through ``security -i``'s standard input;
- ``secret-service``: Linux's libsecret through ``secret-tool``, the value on its standard input;
- ``systemd-creds``: Linux's systemd credentials (``systemd-creds --user``, systemd 256 or later), each value encrypted
  into ``$BRAIN_HOME/vault/creds/<key>.cred`` with the TPM2 chip and systemd's host key: for a Linux without a desktop
  keyring (a server). Without a TPM2 systemd uses its host key alone, a file of the same disk: never by itself, only
  when ``BRAIN_KEYSTORE`` names this keystore; a fleet mixes machines with and without a TPM, since each machine's key
  is its own. Chosen by itself up to the newest systemd whose entries' headers the brain knows (263);
- ``keyring``: the Python keyring package when it is importable (any system);
- ``file``: ``$BRAIN_VAULT_IDENTITY_FILE``, a file the owner mounts (a container instance's Secret): read only;
- ``memory``: a process-local dict, for the tests only (``BRAIN_KEYSTORE=memory``).

:func:`choose` picks ``$BRAIN_KEYSTORE`` when set, else the file when ``$BRAIN_VAULT_IDENTITY_FILE`` is set, else the
keystore this machine's key was created in (its record, given by the caller), else the system's own: Credential Manager,
the keychain, on Linux the Secret Service when one answers with a keyring to write to, then ``systemd-creds`` when
systemd is 256 to 263 and a TPM2 is there, then keyring when it has a desktop's keyring behind it; none otherwise
(the vault is then "available, off" on this machine). It says why, and ``brain vault status`` shows it. On Linux a key
that is there but does not open is an error (:class:`KeystoreError`), never read as no key: a caller would create
another one over it.
A value is one line of text: a caller encodes a binary or multi-line key (base64).
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import sys
from typing import NamedTuple

SERVICE = "brain-vault"
BACKENDS = ("wincred", "keychain", "secret-service", "systemd-creds", "keyring", "file", "memory")
PLATFORM = sys.platform
PROBE_S = 10   # seconds given to a program asked whether its keystore can be used here


class KeystoreError(RuntimeError):
    """The keystore refused or failed: the message never holds the value."""


class Backend:
    name = ""
    own = "this system's own"     # why a new key goes there, when it is available

    def available(self) -> bool:
        """Whether this machine can have this keystore at all (its system, its program)."""
        return True

    def fit(self) -> tuple[bool, str]:
        """Whether a new key goes there by itself, and why; '' for a keystore of another system."""
        return (True, self.own) if self.available() else (False, "")

    def sealed_by(self, key: str) -> str:
        """What encrypts the entry of ``key``, when the keystore has several ways ('' otherwise)."""
        return ""

    def unsure(self, key: str) -> bool:
        """Whether "no such key" may be a lock this keystore cannot tell from a missing entry."""
        return False

    def get(self, key: str) -> str | None:
        raise NotImplementedError

    def set(self, key: str, value: str) -> None:
        raise NotImplementedError

    def delete(self, key: str) -> bool:
        raise NotImplementedError


def _one_line(value: str) -> str:
    if not isinstance(value, str) or not value or "\n" in value or "\r" in value:
        raise KeystoreError("a keystore value is one non-empty line (encode a binary or multi-line key)")
    return value


class Memory(Backend):
    """The tests' keystore: a dict shared by the process."""
    name = "memory"
    data: dict[str, str] = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = _one_line(value)

    def delete(self, key):
        return self.data.pop(key, None) is not None


class File(Backend):
    """A file the owner mounts: one identity, whatever the key asked; never written by the brain."""
    name = "file"

    def __init__(self, path: str):
        self.path = path

    def available(self):
        return os.path.isfile(self.path)

    def get(self, key):
        try:
            with open(self.path, encoding="utf-8") as f:
                text = f.read().strip()
        except OSError:
            return None
        return text or None

    def set(self, key, value):
        raise KeystoreError(f"the file keystore is read only: the owner mounts it ({self.path})")

    def delete(self, key):
        raise KeystoreError("the file keystore is read only: the owner removes it")


class WinCred(Backend):
    """Windows' Credential Manager, generic credentials named ``brain-vault/<key>``."""
    name = "wincred"
    TYPE_GENERIC, PERSIST_LOCAL_MACHINE, NOT_FOUND = 1, 2, 1168

    def available(self):
        return PLATFORM == "win32"

    def _api(self):
        import ctypes
        from ctypes import wintypes

        class FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

        class CREDENTIAL(ctypes.Structure):
            _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                        ("Comment", wintypes.LPWSTR), ("LastWritten", FILETIME),
                        ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                        ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                        ("UserName", wintypes.LPWSTR)]

        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        adv.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
        adv.CredWriteW.restype = wintypes.BOOL
        adv.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
        adv.CredReadW.restype = wintypes.BOOL
        adv.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        adv.CredDeleteW.restype = wintypes.BOOL
        adv.CredFree.argtypes = [ctypes.c_void_p]
        return ctypes, adv, CREDENTIAL

    @staticmethod
    def target(key: str) -> str:
        return f"{SERVICE}/{key}"

    def get(self, key):
        ctypes, adv, CREDENTIAL = self._api()
        ptr = ctypes.POINTER(CREDENTIAL)()
        if not adv.CredReadW(self.target(key), self.TYPE_GENERIC, 0, ctypes.byref(ptr)):
            err = ctypes.get_last_error()
            if err == self.NOT_FOUND:
                return None
            raise KeystoreError(f"Credential Manager: read failed (error {err})")
        try:
            cred = ptr.contents
            return bytes(cred.CredentialBlob[:cred.CredentialBlobSize]).decode("utf-8")
        finally:
            adv.CredFree(ptr)

    def set(self, key, value):
        ctypes, adv, CREDENTIAL = self._api()
        blob = _one_line(value).encode("utf-8")
        buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        cred = CREDENTIAL()
        cred.Type, cred.TargetName, cred.Persist = self.TYPE_GENERIC, self.target(key), self.PERSIST_LOCAL_MACHINE
        cred.Comment, cred.UserName = "brain vault: this machine's key", SERVICE
        cred.CredentialBlobSize, cred.CredentialBlob = len(blob), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
        if not adv.CredWriteW(ctypes.byref(cred), 0):
            raise KeystoreError(f"Credential Manager: write failed (error {ctypes.get_last_error()})")

    def delete(self, key):
        ctypes, adv, _ = self._api()
        if adv.CredDeleteW(self.target(key), self.TYPE_GENERIC, 0):
            return True
        if ctypes.get_last_error() == self.NOT_FOUND:
            return False
        raise KeystoreError(f"Credential Manager: delete failed (error {ctypes.get_last_error()})")


def _run(argv: list[str], stdin: str | None = None, timeout: float = 30) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout,
                              stdin=None if stdin is not None else subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise KeystoreError(f"{argv[0]}: {type(exc).__name__}") from None


def _said(r: subprocess.CompletedProcess, *secrets: str) -> str:
    """Why a program failed: its exit code and its last line on stderr, left out when it holds one of ``secrets``."""
    lines = [x.strip() for x in (r.stderr or "").splitlines() if x.strip()]
    last = lines[-1][:200] if lines and not any(x and x in (r.stderr or "") for x in secrets) else ""
    return f"exit {r.returncode}" + (f": {last}" if last else "")


class Keychain(Backend):
    """macOS's login keychain, generic passwords of service ``brain-vault``."""
    name = "keychain"
    run = staticmethod(_run)

    def available(self):
        return PLATFORM == "darwin" and bool(shutil.which("security"))

    def get(self, key):
        r = self.run(["security", "find-generic-password", "-s", SERVICE, "-a", key, "-w"])
        return r.stdout.strip() or None if r.returncode == 0 else None

    def set(self, key, value):
        value = _one_line(value)
        if '"' in value or "\\" in value:
            raise KeystoreError("keychain: a value with quotes or backslashes (encode it)")
        r = self.run(["security", "-i"], stdin=f'add-generic-password -U -s {SERVICE} -a {key} -w "{value}"\n')
        if r.returncode:
            raise KeystoreError(f"keychain: write failed (exit {r.returncode})")

    def delete(self, key):
        return self.run(["security", "delete-generic-password", "-s", SERVICE, "-a", key]).returncode == 0


class SecretService(Backend):
    """Linux's Secret Service (GNOME Keyring, KWallet) through secret-tool."""
    name = "secret-service"
    run = staticmethod(_run)

    def available(self):
        return PLATFORM.startswith("linux") and bool(shutil.which("secret-tool"))

    def fit(self):
        """A desktop's: a Secret Service answers and has a keyring to write to, or a desktop's session to create one.
        ``secret-tool`` on a server is neither: no service answers, or one (gnome-keyring) that can keep nothing."""
        if not self.available():
            return False, "secret-tool is not installed" if PLATFORM.startswith("linux") else ""
        try:
            self._lookup("probe", timeout=PROBE_S)       # no such entry: it reads nothing
            if self.no_keyring():
                return False, self.NO_KEYRING
        except KeystoreError as exc:
            return False, str(exc)
        return True, "a desktop's Secret Service answers"

    NO_KEYRING = "a Secret Service with no keyring to write to (no desktop session)"

    def no_keyring(self) -> bool:
        """Whether the Secret Service answers with no keyring to write to and no desktop's session to create one
        (gnome-keyring on a server): whoever writes to it through D-Bus, ``secret-tool`` or the keyring package."""
        graphical = os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
        if graphical or not shutil.which("busctl"):
            return False
        r = self._ask("ReadAlias", "s", "default", timeout=PROBE_S)
        return r.returncode == 0 and r.stdout.strip() == 'o "/"'

    def get(self, key):
        value = self._lookup(key)
        if value is None and self._locked(key):
            raise KeystoreError(f"the Secret Service could not be read (the entry {key} is in a locked keyring): "
                                "unlock it in the desktop's session")
        return value

    def _ask(self, *call, **limits):
        """A method of the Secret Service that reads no value."""
        return self.run(["busctl", "--user", "call", "org.freedesktop.secrets", "/org/freedesktop/secrets",
                         "org.freedesktop.Secret.Service", *call], **limits)

    def unsure(self, key):
        return self._locked(key) is None

    def _locked(self, key) -> bool | None:
        """Whether an entry is there behind a lock nobody opened: ``secret-tool`` then says nothing, as for none.
        ``SearchItems`` names the unlocked and the locked ones (two counted lists of paths), never a value; None when
        it cannot be asked (no busctl: a Linux without systemd)."""
        if not shutil.which("busctl"):
            return None
        r = self._ask("SearchItems", "a{ss}", "2", "service", SERVICE, "account", key)
        words = (r.stdout or "").split() if r.returncode == 0 else []
        counts = [int(w) for w in words if w.isdigit()]
        return counts[1] > 0 if words[:1] == ["aoao"] and len(counts) == 2 else None

    def _lookup(self, key, **limits):
        r = self.run(["secret-tool", "lookup", "service", SERVICE, "account", key], **limits)
        if r.returncode == 0:
            return r.stdout.strip() or None
        # it exits 1 for "no such entry" too, then says nothing: its own line on stderr is a failure, never "no key"
        if any(x.startswith("secret-tool: ") for x in (r.stderr or "").splitlines()):
            raise KeystoreError(f"the Secret Service could not be read ({_said(r)})")
        return None

    def set(self, key, value):
        r = self.run(["secret-tool", "store", f"--label={SERVICE} {key}", "service", SERVICE, "account", key],
                     stdin=_one_line(value))
        if r.returncode:
            raise KeystoreError(f"secret-tool: write failed ({_said(r, value)}); the desktop's keyring must be open")

    def delete(self, key):
        return self.run(["secret-tool", "clear", "service", SERVICE, "account", key]).returncode == 0


class SystemdCreds(Backend):
    """systemd's credentials as a user (``systemd-creds --user``): each value encrypted to a file, the plain value only
    on the tool's standard input and output.

    systemd seals with the TPM2 and its host key when it can, else with the host key alone, and exits 0 either way: an
    ordinary user's ``--with-key`` never reaches the service that seals. So each new entry's own header is read: one
    sealed without the TPM2 is refused, unless ``BRAIN_KEYSTORE`` named this keystore (``host_key``) or the entry it
    replaces was already so; one whose header the brain does not know is refused the same way, as what it is, never as
    one without the TPM2."""
    name = "systemd-creds"
    run = staticmethod(_run)
    host_key = True      # an entry under the host key alone is accepted; False when the brain chose it (backend)
    VERSION = 256        # systemd-creds --user
    NEWEST = 263         # the newest systemd whose headers SEALS was checked against: a newer one is not chosen
    # An entry begins with the id of the key that seals it (struct encrypted_credential_header): every id systemd 256
    # to 263 writes (src/shared/creds-util.h), whether the TPM2 then the host key seal it (CRED_KEY_REQUIRES_TPM2,
    # CRED_KEY_REQUIRES_HOST), and what else binds it. systemd 262 pins the TPM2's storage root key into a new entry,
    # under six new ids: a user's entry is BY_HOST_AND_TPM2_HMAC_SCOPED up to 261, ..._SCOPED_PINNED_SRK from 262.
    PK, SRK, BOTH = "signed PCR policy", "pinned SRK", "signed PCR policy, pinned SRK"
    SEALS: dict[str, tuple[bool, bool, str]] = {
        # CRED_AES256_GCM_BY_HOST, then _SCOPED
        "5a1c6a86df9d4096b1d5a65e0862f19a": (False, True, ""), "55b9ed1d38594d43a8319d2ebb332ac6": (False, True, ""),
        # CRED_AES256_GCM_BY_TPM2_HMAC, then _WITH_PK
        "0c7cc07b117645919c4b0bea08bc20fe": (True, False, ""), "faf7eb9341e3412ca1a436f95a29362f": (True, False, PK),
        # CRED_AES256_GCM_BY_HOST_AND_TPM2_HMAC, _SCOPED, _WITH_PK, _WITH_PK_SCOPED
        "93a894094874449090caf2fc93cab553": (True, True, ""), "ef4ac13679a9480ea7db68897f9f165d": (True, True, ""),
        "af4950a849134eb1a73846304ff30c05": (True, True, PK), "adbc4ca3efb64201ba881b6f2e4095ea": (True, True, PK),
        # from systemd 262: CRED_AES256_GCM_BY_TPM2_HMAC_PINNED_SRK, then _WITH_PK_PINNED_SRK
        "d4062dfb71ad4c86804b40ef1180f1fc": (True, False, SRK), "5e2d5c7603724eaf843c6fb5f64098f5": (True, False, BOTH),
        # CRED_AES256_GCM_BY_HOST_AND_TPM2_HMAC_PINNED_SRK, _SCOPED_PINNED_SRK, _WITH_PK_PINNED_SRK, _WITH_PK_SCOPED_...
        "1414258818a240cd900bce862db5c7b9": (True, True, SRK), "2a1f877a4275431ab3f9ed1f5d8f6601": (True, True, SRK),
        "afbfeaaceb6a4a3795419d135c47f37b": (True, True, BOTH), "16e492949f94400286758f94b7c52bc7": (True, True, BOTH),
        # CRED_AES256_GCM_BY_NULL: no key at all
        "058469daf6f54324800549da0f8ea2fb": (False, False, ""),
    }
    TPM2, HOST, NULL = "TPM2 and host key", "host key only, no TPM2", "no key at all (systemd's null key)"
    UNKNOWN = "a header the brain does not know"

    def available(self):
        return PLATFORM.startswith("linux") and bool(shutil.which("systemd-creds"))

    def fit(self):
        if not self.available():
            return False, "systemd-creds is not installed" if PLATFORM.startswith("linux") else ""
        try:
            m = re.match(r"systemd (\d+)", self.run(["systemd-creds", "--version"], timeout=PROBE_S).stdout or "")
            version = int(m.group(1)) if m else 0
            if version < self.VERSION:
                return False, f"systemd {version or '?'}, {self.VERSION} or later is needed"
            if version > self.NEWEST:
                return False, (f"systemd {version} is newer than the brain knows ({self.VERSION} to {self.NEWEST}): it "
                               "could not tell that the TPM2 seals a key there; BRAIN_KEYSTORE=systemd-creds uses it")
            # 0 only when systemd itself can use the chip (firmware, driver, libraries); 257 moved the verb
            tool = "systemd-analyze" if version > 256 and shutil.which("systemd-analyze") else "systemd-creds"
            r = self.run([tool, "has-tpm2"], timeout=PROBE_S)
            if r.returncode:
                lacks = ", ".join(x[1:] for x in (r.stdout or "").splitlines() if x.startswith("-"))
                return False, f"no TPM2 systemd can use ({f'missing: {lacks}; ' if lacks else ''}{tool} has-tpm2)"
        except KeystoreError as exc:
            return False, str(exc)
        return True, f"systemd {version} and a TPM2"

    @staticmethod
    def folder():
        from . import paths   # noqa: PLC0415 - paths imports nothing of the vault
        return paths.brain_home() / "vault" / "creds"

    def file(self, key: str):
        if not key or "/" in key or "\\" in key or key.startswith("."):
            raise KeystoreError(f"systemd-creds: {key!r} is not a credential's name")
        return self.folder() / f"{key}.cred"

    @classmethod
    def _seal(cls, f) -> str:
        """What an entry is sealed with, in words: its header's first 16 bytes name it (base64, as systemd writes)."""
        try:
            head = base64.b64decode("".join(f.read_text(encoding="ascii").split())[:24], validate=True)[:16].hex()
        except (OSError, ValueError):
            head = ""
        if head not in cls.SEALS:
            return f"{cls.UNKNOWN} ({head or 'unreadable'})"
        tpm2, host, extra = cls.SEALS[head]
        said = cls.TPM2 if tpm2 and host else "TPM2 only, no host key" if tpm2 else cls.HOST if host else cls.NULL
        return f"{said} ({extra})" if extra else said

    @classmethod
    def _chip(cls, seal: str) -> bool:
        """Whether the TPM2 seals an entry, as :meth:`_seal` says it."""
        return seal.startswith("TPM2")

    def sealed_by(self, key):
        f = self.file(key)
        return self._seal(f) if f.is_file() else ""

    def get(self, key):
        f = self.file(key)
        if not f.is_file():
            return None
        r = self._decrypt(key, f)
        value = r.stdout.strip() if r.returncode == 0 else ""
        if not value:
            raise KeystoreError(f"{f} is there but could not be opened (systemd-creds, {_said(r)}): made on another "
                                "machine or by another user, a TPM2 cleared or a firmware setting changed since, or "
                                "systemd's credentials service not answering. It is left as it is, and no new key is "
                                "made over it: delete it yourself once you give that key up")
        return value

    def _decrypt(self, key, f):
        return self.run(["systemd-creds", "--user", "decrypt", f"--name={key}", str(f), "-"])

    def _refused(self, key: str, seal: str) -> str:
        """Why a new entry sealed so is not kept ('' when it is): one sealed with the TPM2 always is; none without a
        key at all; the host key alone, or a header the brain does not know, when asked by name or when the entry it
        replaces was already so (a rotation moves ``<key>`` to ``<key>-previous``, as protected as it was)."""
        if self._chip(seal):
            return ""
        if seal == self.NULL:
            return "systemd-creds wrote the key with no key at all (its null key): refused, nothing kept"
        if self.host_key:
            return ""
        old = next((f for f in (self.file(key), self.file(key.removesuffix("-previous"))) if f.is_file()), None)
        if old is not None and self._seal(old) == seal:
            return ""
        if seal == self.HOST:
            return ("systemd-creds sealed the key without the TPM2 (its host key alone, a file of this disk): refused, "
                    "nothing kept; BRAIN_KEYSTORE=systemd-creds accepts it")
        kept = ", the entry in place left as it is" if self.file(key).is_file() else ""
        return (f"systemd-creds wrote the key under {seal}: whether the TPM2 seals it cannot be told, so it is "
                f"refused and nothing kept{kept}; the brain knows the headers of systemd {self.VERSION} to "
                f"{self.NEWEST}. A brain that knows this one, or BRAIN_KEYSTORE=systemd-creds, accepts it")

    def set(self, key, value):
        f = self.file(key)
        f.parent.mkdir(parents=True, exist_ok=True)
        part = f.with_name(f.name + ".part")
        try:
            r = self.run(["systemd-creds", "--user", "encrypt", "--with-key=auto", f"--name={key}", "-", str(part)],
                         stdin=_one_line(value))
            if r.returncode:
                raise KeystoreError(f"systemd-creds: encrypt failed ({_said(r, value)})")
            refused = self._refused(key, self._seal(part))
            if refused:
                raise KeystoreError(refused)
            r = self._decrypt(key, part)
            if r.returncode or r.stdout.strip() != value.strip():
                raise KeystoreError(f"systemd-creds: the new entry does not open (exit {r.returncode}): not kept")
            os.replace(part, f)
        finally:
            part.unlink(missing_ok=True)

    def delete(self, key):
        f = self.file(key)
        if not f.is_file():
            return False
        f.unlink()
        return True


class Keyring(Backend):
    """The Python keyring package. A first key goes there by itself only when a desktop's keyring is behind it: without
    one the package is importable all the same, then refuses everything, or (keyrings.alt) writes in clear."""
    name = "keyring"

    def _mod(self):
        import keyring  # noqa: PLC0415 - optional
        return keyring

    def available(self):
        try:
            self._mod()
        except ImportError:
            return False
        return True

    def fit(self):
        if not self.available():
            return False, ""
        try:
            chosen = self._mod().get_keyring()
            first = (getattr(chosen, "backends", None) or [chosen])[0]     # several: a chain, the best one first
            good = first.priority >= 1       # keyring's own line between a system's keyring and a fallback
        except Exception as exc:     # a third party's backends: any type of error
            return False, f"the keyring package does not answer ({type(exc).__name__})"
        if not good:
            return False, f"the keyring package has no desktop's keyring behind it ({type(first).__module__})"
        if self.SECRET_SERVICE.search(type(first).__module__):
            try:     # the same Secret Service secret-tool writes to: no keyring there is none for the package either
                none = SecretService().no_keyring()
            except KeystoreError as exc:
                return False, f"the keyring package's Secret Service: {exc}"
            if none:
                return False, f"the keyring package's Secret Service: {SecretService.NO_KEYRING}"
        return True, "the Python keyring package"

    SECRET_SERVICE = re.compile(r"(?i)secretservice|libsecret")    # keyring.backends.SecretService, .libsecret

    def _call(self, name, *args):
        """Any failure of the package or of its backend as a KeystoreError: its type only, never its text."""
        try:
            return getattr(self._mod(), name)(*args)
        except Exception as exc:     # a third party's backends: any type of error
            raise KeystoreError(f"the keyring package could not be read or written ({type(exc).__name__})") from None

    def get(self, key):
        return self._call("get_password", SERVICE, key)

    def set(self, key, value):
        self._call("set_password", SERVICE, key, _one_line(value))

    def delete(self, key):
        try:
            self._mod().delete_password(SERVICE, key)
        except Exception:  # noqa: BLE001 - keyring's PasswordDeleteError: not there
            return False
        return True


def make(name: str) -> Backend:
    if name not in BACKENDS:
        raise KeystoreError(f"unknown keystore {name!r} (one of {', '.join(BACKENDS)})")
    if name == "file":
        return File(os.environ.get("BRAIN_VAULT_IDENTITY_FILE", ""))
    return {"wincred": WinCred, "keychain": Keychain, "secret-service": SecretService, "systemd-creds": SystemdCreds,
            "keyring": Keyring, "memory": Memory}[name]()


class Choice(NamedTuple):
    """The keystore this machine uses (None: none here) and why."""
    name: str | None
    why: str


_FITS: dict[str, tuple[bool, str]] = {}   # what the programs answered, once per process


def _fit(b: Backend) -> tuple[bool, str]:
    if b.name not in _FITS:
        _FITS[b.name] = b.fit()
    return _FITS[b.name]


def _in_a_test() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST")) and not os.environ.get("BRAIN_TEST_KEYSTORE")


def _refuse_in_a_test(name: str) -> None:
    """Under pytest, this machine's real keystore is refused unless BRAIN_TEST_KEYSTORE asks for it: a test that lost
    its BRAIN_KEYSTORE=memory would otherwise write the owner's device key (it happened on 2026-11-03)."""
    if name not in ("memory", "file") and _in_a_test():
        raise KeystoreError(f"a test reached this machine's keystore ({name}): tests use BRAIN_KEYSTORE=memory "
                            "(monkeypatch.context(), never monkeypatch.undo())")


def choose(held: str | None = None) -> Choice:
    """$BRAIN_KEYSTORE, else the mounted file, else ``held`` (the keystore this machine's key was created in: a key is
    never looked for elsewhere because a program was installed or a desktop is closed), else the first that fits, else
    none with what each lacks. KeystoreError when ``held`` is not here: another keystore would read as "no key"."""
    forced = os.environ.get("BRAIN_KEYSTORE")
    if forced:
        return Choice(make(forced).name, "BRAIN_KEYSTORE names it")
    if os.environ.get("BRAIN_VAULT_IDENTITY_FILE"):
        return Choice("file", "BRAIN_VAULT_IDENTITY_FILE names the key file")
    if held and held not in ("memory", "file"):
        if not make(held).available():
            raise KeystoreError(f"this machine's key was created in the {held} keystore, which is not here: bring it "
                                "back, or name another one with BRAIN_KEYSTORE to make a new key there")
        return Choice(held, "this machine's key was created there")
    if _in_a_test():    # nothing is probed: the first one that could be here is refused by backend()
        found = next((b for b in (WinCred(), Keychain(), SecretService(), Keyring()) if b.available()), None)
        return Choice(found.name if found else None, "a test")
    lacks = []
    for b in (WinCred(), Keychain(), SecretService(), SystemdCreds(), Keyring()):
        ok, why = _fit(b)
        if ok:
            return Choice(b.name, "; ".join([why, *lacks]))
        if why:
            lacks.append(f"{b.name}: {why}")
    return Choice(None, "; ".join(lacks))


def backend(held: str | None = None) -> Backend | None:
    """The keystore :func:`choose` names; None when this machine has none."""
    pick = choose(held)
    if pick.name is None:
        return None
    _refuse_in_a_test(pick.name)
    b = make(pick.name)
    if isinstance(b, SystemdCreds):
        b.host_key = bool(os.environ.get("BRAIN_KEYSTORE"))
    return b


def ways() -> str:
    """What gives a machine without a keystore one: its owner's choice."""
    if not PLATFORM.startswith("linux"):
        return "Credential Manager (Windows), the keychain (macOS) or the Python keyring package"
    return ("a TPM2 systemd can use (turned on in the firmware, the libtss2 libraries installed) and systemd 256 to "
            f"{SystemdCreds.NEWEST}; or a key file you make and mount, for the vault only (BRAIN_VAULT_IDENTITY_FILE); "
            "or BRAIN_KEYSTORE=systemd-creds, which accepts systemd's host key alone, a file of the same disk "
            "(docs/vault.md, « Where each machine keeps its key »)")


def none_here() -> str:
    """Why this machine has no keystore, and what gives it one: the message of every command that needs one."""
    why = choose().why
    return "no keystore on this machine" + (f" ({why})" if why else "") + f". Its owner's choice: {ways()}"
