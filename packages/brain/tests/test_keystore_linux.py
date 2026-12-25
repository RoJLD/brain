"""The keystore a Linux chooses by itself (wi-brain-vault-systemd-creds-proof): a desktop's Secret Service, else
systemd-creds with systemd 256 to 263 and a TPM2, else none; a key stays where it was created; an entry that does not
open is never read as no key. Every program is faked here (:class:`Linux`) and this machine's own keystores are made to
refuse, so no test reaches them whatever the code under test picks."""

import base64
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from brain import cli, config, keystore, msg, msgseal, uninstall, vault

FAKE = Path(__file__).parent / "fixtures" / "fake_age.py"
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
# systemd's src/shared/creds-util.h: a user's entry under the host key alone, then with the TPM2 up to 261, then
# from 262 (its SRK pinned), then that with a signed PCR policy
HOST, CHIP = "55b9ed1d38594d43a8319d2ebb332ac6", "ef4ac13679a9480ea7db68897f9f165d"
PINNED, PINNED_PK = "2a1f877a4275431ab3f9ed1f5d8f6601", "16e492949f94400286758f94b7c52bc7"
NO_BUS = "secret-tool: Cannot autolaunch D-Bus without X11 $DISPLAY\n"


class Linux:
    """A Linux machine: its systemd, its TPM2, its secret-tool ("" none installed, "no-service", "no-collection" a
    Secret Service with no keyring to write to, "desktop"), the programs' calls recorded."""

    def __init__(self, monkeypatch):
        self.systemd, self.tpm, self.secret_tool = 259, True, ""
        self.chip_works = True      # False: the chip is seen, the seal to it fails, systemd goes on without it
        self.opens = True           # False: an entry does not open (the TPM2 cleared, the service refuses)
        self.dead: set[str] = set()     # entries that do not open, the others do (made before the TPM2 was cleared)
        self.refuses = ""           # the entry systemd-creds fails to make
        self.header = ""            # the id a new entry begins with, when not the one this systemd writes
        self.busctl = True          # False: a Linux without systemd's busctl
        self.locked = False         # the desktop's keyring: secret-tool then says nothing, as for no entry
        self.secrets: dict[str, str] = {}
        self.calls: list[list[str]] = []
        real = shutil.which

        def which(name, *a, **k):
            here = {"systemd-creds": self.systemd, "systemd-analyze": self.systemd,
                    "busctl": self.systemd and self.busctl,
                    "secret-tool": self.secret_tool, "security": ""}
            return (f"/usr/bin/{name}" if here[name] else None) if name in here else real(name, *a, **k)

        def refuse(*a, **k):
            raise AssertionError("a test reached this machine's own keystore")

        def no_module(*a, **k):
            raise ImportError("no keyring package")

        monkeypatch.setattr(keystore.WinCred, "_api", refuse)
        monkeypatch.setattr(keystore.Keychain, "run", staticmethod(refuse))
        monkeypatch.setattr(keystore.Keyring, "_mod", no_module)
        monkeypatch.setattr(keystore, "_run", refuse)
        monkeypatch.setattr(keystore.SystemdCreds, "run", staticmethod(self.run))
        monkeypatch.setattr(keystore.SecretService, "run", staticmethod(self.run))
        monkeypatch.setattr(shutil, "which", which)
        monkeypatch.setattr(keystore, "PLATFORM", "linux", raising=False)
        monkeypatch.setattr(keystore, "_FITS", {}, raising=False)
        for var in ("DISPLAY", "WAYLAND_DISPLAY"):
            monkeypatch.delenv(var, raising=False)
        monkeypatch.setenv("BRAIN_TEST_KEYSTORE", "faked")   # the programs above are fakes: the guard lets them run

    def forget(self):
        """A new process: what was probed is forgotten."""
        getattr(keystore, "_FITS", {}).clear()

    def run(self, argv, stdin=None, timeout=30):
        self.calls.append(argv)
        code, out, err = getattr(self, "_" + argv[0].replace("-", "_"))(argv, stdin)
        return subprocess.CompletedProcess(argv, code, out, err)

    def _busctl(self, argv, stdin):
        if self.secret_tool in ("", "no-service"):
            return 1, "", "Call failed: The name is not activatable\n"
        if "SearchItems" in argv:
            path = '"/org/freedesktop/secrets/x/1"'
            return 0, ("aoao 0 0\n" if argv[-1] not in self.secrets else
                       f"aoao 0 1 {path}\n" if self.locked else f"aoao 1 {path} 0\n"), ""
        return 0, 'o "/"\n' if self.secret_tool == "no-collection" else 'o "/org/freedesktop/secrets/x"\n', ""

    def _secret_tool(self, argv, stdin):
        if self.secret_tool == "no-service":
            return 1, "", NO_BUS
        key = argv[-1]
        if argv[1] == "store":
            if self.secret_tool == "no-collection":
                return 1, "", "secret-tool: Object does not exist at path\n"
            self.secrets[key] = stdin
            return 0, "", ""
        if argv[1] == "clear":
            return (0 if self.secrets.pop(key, None) else 1), "", ""
        return (0, self.secrets[key], "") if key in self.secrets and not self.locked else (1, "", "")

    def _systemd_analyze(self, argv, stdin):
        assert argv[1] == "has-tpm2"
        lacks = "partial\n+firmware\n+driver\n-libraries\n  -libtss2-mu.so.0\n"
        return (0, "yes\n", "") if self.tpm else (16, lacks, "")

    def _systemd_creds(self, argv, stdin):
        if argv[1] == "--version":
            return 0, f"systemd {self.systemd} ({self.systemd}.1-1)\n+PAM +AUDIT\n", ""
        if argv[1] == "has-tpm2":
            return (0 if self.tpm else 27), "", ""
        assert argv[1] == "--user", argv
        if self.systemd < 256:
            return 1, "", "systemd-creds: unrecognized option '--user'\n"
        name = next(a for a in argv if a.startswith("--name=")).removeprefix("--name=")
        return self._seal(name, stdin, argv[-1]) if argv[2] == "encrypt" else self._open(name, argv[-2])

    def _seal(self, name, value, to):
        """An ordinary user's --with-key never reaches the service: it seals as it can."""
        if name == self.refuses:
            return 1, "", "Failed to encrypt: Connection reset by peer\n"
        chip = CHIP if self.systemd < 262 else PINNED
        head = bytes.fromhex(self.header or (chip if self.tpm and self.chip_works else HOST))
        blob = base64.b64encode(head + bytes(16) + json.dumps([name, value]).encode()).decode()
        Path(to).write_text("\n".join(blob[i:i + 69] for i in range(0, len(blob), 69)) + "\n", encoding="utf-8")
        return 0, "", ""

    def _open(self, name, path):
        if not self.opens or name in self.dead:
            return 1, "", "Failed to unseal secret using TPM2: Operation not permitted\n"
        kept, value = json.loads(base64.b64decode(Path(path).read_text(encoding="utf-8"))[32:])
        return (0, value, "") if kept == name else (1, "", "Name in credential doesn't match expectations.\n")


@pytest.fixture
def linux(monkeypatch):
    return Linux(monkeypatch)


def fake_age() -> dict:
    return {"age": vault.Age([sys.executable, str(FAKE)], [sys.executable, str(FAKE), "keygen"]), "gpg": vault.Gpg([])}


@pytest.fixture
def brain(tmp_path, monkeypatch):
    """The config of an owner's brain whose recipients the test names."""
    root = tmp_path / "brain"
    root.mkdir()
    monkeypatch.setenv("BRAIN_CONFIG", str(root / config.FILE))

    def write(recipients: dict | None = None) -> config.Config:
        data = {"v": 1, "identity": {"owner": "Ada"}, "vault": {"recipients": recipients or {}}}
        (root / config.FILE).write_text(json.dumps(data), encoding="utf-8")
        return config.load(root)

    return write


def creds(brain_home) -> Path:
    return brain_home / "vault" / "creds"


def entries(brain_home) -> dict[str, bytes]:
    return {f.name: f.read_bytes() for f in sorted(creds(brain_home).glob("*"))} if creds(brain_home).is_dir() else {}


def status_text(cfg) -> str:
    return "\n".join(vault.render_status(vault.status(cfg, fake_age())))


# --- the choice ---

@pytest.mark.parametrize("systemd, tpm, secret_tool, display, chosen, why", [
    (259, True, "", "", "systemd-creds", "systemd 259 and a TPM2"),
    (256, True, "", "", "systemd-creds", "systemd 256 and a TPM2"),
    (255, True, "", "", None, "systemd 255, 256 or later"),
    (259, False, "", "", None, "no TPM2 systemd can use (missing: libraries; systemd-analyze has-tpm2)"),
    (0, False, "", "", None, "not installed"),
    (259, True, "desktop", "", "secret-service", "Secret Service"),
    (255, False, "desktop", "", "secret-service", "Secret Service"),
    (259, True, "no-service", "", "systemd-creds", "Cannot autolaunch D-Bus"),        # secret-tool on a server
    (259, False, "no-service", "", None, "Cannot autolaunch D-Bus"),
    (259, True, "no-collection", "", "systemd-creds", "no keyring to write to"),      # gnome-keyring on a server
    (259, True, "no-collection", ":0", "secret-service", "Secret Service"),           # a desktop asks to create one
    (262, True, "", "", "systemd-creds", "systemd 262 and a TPM2"),                   # the TPM2's SRK pinned
    (263, True, "", "", "systemd-creds", "systemd 263 and a TPM2"),
    (264, True, "", "", None, "systemd 264 is newer than the brain knows (256 to 263)"),
])
def test_a_linux_chooses_its_keystore_and_says_why(linux, brain, monkeypatch, systemd, tpm, secret_tool, display,
                                                   chosen, why):
    linux.systemd, linux.tpm, linux.secret_tool = systemd, tpm, secret_tool
    if display:
        monkeypatch.setenv("DISPLAY", display)
    ks = keystore.backend()
    assert (ks.name if ks else None) == chosen
    s = vault.status(brain(), fake_age())
    assert s["keystore"] == chosen and why in s["keystore_why"]
    line = next(x for x in vault.render_status(s) if x.startswith("keystore: "))
    assert line.startswith(f"keystore: {chosen or 'none'}") and why in line


def test_the_programs_are_asked_once_per_process(linux):
    linux.secret_tool = "no-service"
    for _ in range(4):
        assert keystore.backend().name == "systemd-creds"
    asked = [" ".join(c[:2]) for c in linux.calls]
    assert len(asked) == len(set(asked)) == 3   # secret-tool lookup, systemd-creds --version, has-tpm2


def test_a_probe_that_does_not_answer_is_no_keystore(linux, monkeypatch):
    def run(argv, stdin=None, timeout=30):
        raise keystore.KeystoreError(f"{argv[0]}: TimeoutExpired")

    linux.secret_tool = "desktop"
    monkeypatch.setattr(keystore.SecretService, "run", staticmethod(run))
    monkeypatch.setattr(keystore.SystemdCreds, "run", staticmethod(run))
    pick = keystore.choose()
    assert pick.name is None and "TimeoutExpired" in pick.why and keystore.backend() is None


def test_a_linux_without_a_tpm_gets_no_keystore_and_what_to_do(linux, brain, brain_home):
    """No key on the host key alone and none in clear on disk without the owner's word."""
    linux.tpm = False
    cfg = brain()
    with pytest.raises(vault.VaultError, match="no keystore on this machine.*no TPM2") as exc:
        vault.device_init(cfg, "box1", found=fake_age())
    with pytest.raises(msg.MsgError, match="no keystore on this machine.*no TPM2") as told:
        msg.key_init("box1", adapter=fake_age()["age"])
    for text in (str(exc.value), str(told.value), status_text(cfg)):
        assert all(x in text for x in ("BRAIN_VAULT_IDENTITY_FILE", "BRAIN_KEYSTORE=systemd-creds", "docs/vault.md"))
    assert entries(brain_home) == {} and not vault.device_file().exists()


def test_the_variable_stays_an_override(linux, brain, brain_home, monkeypatch):
    linux.secret_tool, linux.tpm = "desktop", False
    monkeypatch.setenv("BRAIN_KEYSTORE", "systemd-creds")
    cfg = brain()
    assert keystore.choose("secret-service") == ("systemd-creds", "BRAIN_KEYSTORE names it")
    assert vault.device_init(cfg, "box1", found=fake_age())["keystore"] == "systemd-creds"
    assert list(entries(brain_home)) == ["device.cred"] and linux.secrets == {}
    assert "host key only" in status_text(cfg)


def test_the_mounted_file_wins_over_the_choice(linux, monkeypatch, tmp_path):
    f = tmp_path / "identity"
    f.write_text("value-2\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_VAULT_IDENTITY_FILE", str(f))
    assert keystore.choose("systemd-creds").name == "file" and keystore.backend("systemd-creds").get("x") == "value-2"


# --- a machine that already has a key ---

def test_a_key_stays_in_the_keystore_that_holds_it(linux, brain, brain_home):
    """A desktop's key in the Secret Service, read later where none answers (a timer, ssh) on a machine with a TPM2:
    the choice does not move, the failure is named, and no second key is made."""
    linux.secret_tool = "desktop"
    cfg = brain()
    assert vault.device_init(cfg, "box1", found=fake_age())["keystore"] == "secret-service"
    assert "AGE-SECRET" in vault.device_value(cfg)
    linux.forget()
    linux.secret_tool = "no-service"
    held = dict(linux.secrets)
    with pytest.raises(vault.VaultError, match="could not be read.*Cannot autolaunch D-Bus"):
        vault.device_value(cfg)
    for rotate in (False, True):
        with pytest.raises(vault.VaultError, match="could not be read"):
            vault.device_init(cfg, "box1", found=fake_age(), rotate=rotate)
    assert entries(brain_home) == {} and linux.secrets == held
    s = vault.status(cfg, fake_age())
    assert s["keystore"] == "secret-service" and "created there" in s["keystore_why"]
    assert "Cannot autolaunch D-Bus" in s["device"]["error"]


def test_a_locked_keyring_is_not_a_missing_key(linux, brain):
    """secret-tool exits 1 without a word for an entry behind a lock, as for none: a new key would then be stored over
    the old one as soon as the owner unlocks the keyring for it."""
    linux.secret_tool = "desktop"
    cfg = brain()
    vault.device_init(cfg, "box1", found=fake_age())
    held = dict(linux.secrets)
    linux.locked = True
    with pytest.raises(vault.VaultError, match="locked keyring"):
        vault.device_init(cfg, "box1", found=fake_age())
    assert linux.secrets == held and "locked keyring" in vault.status(cfg, fake_age())["device"]["error"]
    assert keystore.backend("secret-service").get("no-such-entry") is None


def test_a_lock_nobody_can_ask_about_is_a_doubt_not_a_missing_key(linux, brain):
    """Without busctl (a Linux without systemd) a locked entry cannot be told from none: what device.json and key.json
    record decides, and the owner who gives the key up deletes that file."""
    linux.secret_tool, linux.busctl = "desktop", False
    cfg = brain()
    vault.device_init(cfg, "box1", found=fake_age())
    msg.key_init("box1", adapter=fake_age()["age"])
    held = dict(linux.secrets)
    linux.locked = True
    with pytest.raises(vault.VaultError, match="may be behind a locked keyring"):
        vault.device_init(cfg, "box1", found=fake_age())
    with pytest.raises(msg.MsgError, match="may be behind a locked keyring"):
        msg.key_init("box1", adapter=fake_age()["age"])
    assert linux.secrets == held
    linux.locked = False
    del linux.secrets["device"]
    vault.device_file().unlink()
    assert vault.device_init(cfg, "box1", found=fake_age())["keystore"] == "secret-service"


@pytest.mark.parametrize("module, priority, fits", [
    ("keyring.backends.fail", 0, False), ("keyrings.alt.file", 0.5, False), ("keyring.backends.SecretService", 5, True)])
def test_the_keyring_package_needs_a_desktop_s_keyring(linux, brain, monkeypatch, module, priority, fits):
    """Importable on a server, the package refuses everything or writes in clear; its errors are the keystore's."""
    class NoKeyringError(RuntimeError):
        pass

    class Package:
        get_keyring = staticmethod(lambda: type("Keyring", (), {"__module__": module, "priority": priority})())

        @staticmethod
        def get_password(service, key):
            raise NoKeyringError("no recommended backend")

    linux.tpm = False
    monkeypatch.setattr(keystore.Keyring, "_mod", lambda self: Package)
    pick = keystore.choose()
    assert pick.name == ("keyring" if fits else None) and (fits or module in pick.why)
    with pytest.raises(keystore.KeystoreError, match="NoKeyringError"):
        keystore.backend("keyring").get("device")


@pytest.mark.parametrize("module", ["keyring.backends.SecretService", "keyring.backends.libsecret"])
@pytest.mark.parametrize("tool, display, chosen", [
    (True, "", None), (True, ":0", "secret-service"), (False, "", None), (False, ":0", "keyring")])
def test_the_keyring_package_is_not_taken_for_the_secret_service_just_refused(linux, monkeypatch, module, tool,
                                                                              display, chosen):
    """gnome-keyring on a server: secret-tool refused for no keyring to write to, then the package's own backend to the
    same Secret Service (priority 5) was taken, and refused every write. Without secret-tool installed the package asks
    the same; a desktop's session may create a keyring."""
    linux.tpm, linux.secret_tool = False, "no-collection"
    if not tool:
        monkeypatch.setattr(shutil, "which", lambda name, *a, **k: "/usr/bin/busctl" if name == "busctl" else None)
    if display:
        monkeypatch.setenv("DISPLAY", display)
    package = type("Package", (), {"get_keyring": staticmethod(
        lambda: type("Keyring", (), {"__module__": module, "priority": 5})())})
    monkeypatch.setattr(keystore.Keyring, "_mod", lambda self: package)
    pick = keystore.choose()
    assert pick.name == chosen
    if not chosen:
        assert "keyring: the keyring package's Secret Service: a Secret Service with no keyring to write to" in pick.why


def test_a_key_in_the_keyring_package_stays_there(linux, monkeypatch):
    class Package:
        data = {("brain-vault", "device"): "value-5"}
        get_password = staticmethod(lambda service, key: Package.data.get((service, key)))

    monkeypatch.setattr(keystore.Keyring, "_mod", lambda self: Package)
    assert keystore.backend("keyring").get("device") == "value-5"
    assert keystore.backend().name == "systemd-creds"   # a new key: before the keyring package


@pytest.mark.parametrize("tpm, sealed", [(True, "TPM2 and host key"), (False, "host key only")])
def test_a_key_made_with_the_variable_is_found_without_it(linux, brain, brain_home, monkeypatch, tpm, sealed):
    """BRAIN_KEYSTORE=systemd-creds at its creation, as docs/vault.md asked; then the variable gone, a desktop keyring
    installed. On the host key alone, which the owner chose then, it keeps opening and rotates the same way."""
    linux.tpm = tpm
    cfg = brain()
    with monkeypatch.context() as m:
        m.setenv("BRAIN_KEYSTORE", "systemd-creds")
        vault.device_init(cfg, "box1", found=fake_age())
    linux.secret_tool = "desktop"
    value = vault.device_value(cfg)
    assert value.startswith("AGE-SECRET-KEY-") and sealed in status_text(cfg)
    facts = vault.device_init(cfg, found=fake_age(), rotate=True)
    assert facts["keystore"] == "systemd-creds" and linux.secrets == {}
    assert sorted(entries(brain_home)) == ["device-previous.cred", "device.cred"]
    assert vault.device_value(cfg) != value == vault.machine_keystore().get("device-previous")


def test_the_message_keys_stay_where_they_were_made(linux, brain, brain_home):
    """Their own record (stream/key.json), apart from the device key's."""
    brain()
    linux.secret_tool = "desktop"
    msg.key_init("box1", adapter=fake_age()["age"])
    assert set(linux.secrets) == {msg.KEYSTORE_KEY, msg.SIGN_KEY}
    linux.forget()
    linux.secret_tool = "no-service"
    for read in (msgseal._identity, lambda: msg.sign({"id": "m1"}, "box1"),
                 lambda: msg.key_init("box1", adapter=fake_age()["age"])):
        with pytest.raises(msg.MsgError, match="could not be read.*Cannot autolaunch D-Bus") as exc:
            read()
        assert exc.value.code == 2
    assert entries(brain_home) == {}


@pytest.mark.parametrize("held, says", [("wincred", "wincred.*not here"), ("vault-9000", "unknown keystore"),
                                        ("secret-service", "secret-service.*not here")])
def test_a_recorded_keystore_that_is_not_here_is_said_not_replaced(linux, brain, held, says):
    vault.save_device({"name": "box1", "adapter": "age", "keystore": held, "public": "age1x"})
    cfg = brain({"box1": {"kind": "device", "age": "age1x"}})
    with pytest.raises(vault.VaultError, match=says):
        vault.device_value(cfg)
    with pytest.raises(vault.VaultError, match=says):
        vault.device_init(cfg, "box1", found=fake_age())
    s = vault.status(cfg, fake_age())
    assert s["keystore"] is None and not s["device"]["in_keystore"] and s["device"]["error"]


# --- an entry that does not open ---

def test_an_entry_that_does_not_open_is_not_a_missing_key(linux, brain, brain_home, capsys):
    cfg = brain()
    facts = vault.device_init(cfg, "box1", found=fake_age())
    cfg = brain({"box1": {"kind": "device", "age": facts["public"]},
                 "recovery": {"kind": "recovery", "age": fake_age()["age"].keygen("r")[1]}})
    vault.canary(cfg, now=NOW, found=fake_age())
    assert vault.health(cfg, now=NOW, found=fake_age()) == 0
    assert vault.status(cfg, fake_age())["device"]["sealed_by"] == "TPM2 and host key"
    before = entries(brain_home), vault.device_file().read_bytes()
    linux.opens = False
    for rotate in (False, True):     # neither a first key nor a rotation is written over it
        with pytest.raises(vault.VaultError, match="there but could not be opened.*Operation not permitted"):
            vault.device_init(cfg, "box1", found=fake_age(), rotate=rotate)
    assert (entries(brain_home), vault.device_file().read_bytes()) == before
    capsys.readouterr()
    assert vault.health(cfg, now=NOW, found=fake_age()) == 1
    out = capsys.readouterr().out
    assert "could not be opened" in out and "missing from the keystore" not in out
    assert "could not be opened" in status_text(cfg)
    res = vault.canary(cfg, now=NOW, found=fake_age())     # that recipient's error, the others go on
    assert "could not be opened" in res["box1"]["error"] and res["recovery"]["error"] == ""
    (creds(brain_home) / "device.cred").unlink()           # the owner gives it up: now it is missing
    capsys.readouterr()
    vault.health(cfg, now=NOW, found=fake_age())
    assert "missing from the keystore" in capsys.readouterr().out


def test_message_keys_that_do_not_open_are_not_made_again(linux, brain, brain_home):
    brain()
    msg.key_init("box1", adapter=fake_age()["age"])
    before = entries(brain_home)
    assert sorted(before) == ["stream-msg.cred", "stream-sign.cred"]
    linux.opens = False
    for read in (msgseal._identity, lambda: msg.sign({"id": "m1"}, "box1"),
                 lambda: msg.key_init("box1", adapter=fake_age()["age"]),
                 lambda: msg.key_init("box1", rotate=True, adapter=fake_age()["age"])):
        with pytest.raises(msg.MsgError, match="could not be opened") as exc:
            read()
        assert exc.value.code == 2
    assert entries(brain_home) == before


def test_a_previous_key_that_does_not_open_leaves_the_current_one_at_work(linux, brain, brain_home):
    """A chip cleared since a rotation, new keys made: what is left of the old ones stops nothing; status says it."""
    cfg = brain()
    vault.device_init(cfg, "box1", found=fake_age())
    vault.device_init(cfg, found=fake_age(), rotate=True)
    for rotate in (False, True):
        msg.key_init("box1", rotate=rotate, adapter=fake_age()["age"])
    assert len(vault._keys(cfg, fake_age()["age"], "device")) == len(msgseal._identity()) == 2
    linux.dead = {"device-previous", "stream-msg-previous"}
    assert vault._keys(cfg, fake_age()["age"], "device") == [("ident", vault.device_value(cfg))]
    assert len(msgseal._identity()) == 1 and msg.sign({"id": "m1"}, "box1")
    assert "error: the previous device key does not open" in status_text(cfg)


@pytest.mark.parametrize("refused", [msg.KEYSTORE_KEY + "-previous", msg.KEYSTORE_KEY, msg.SIGN_KEY])
def test_a_message_key_rotation_cut_midway_is_undone(linux, brain, brain_home, refused):
    """Run again after a failure, it wrote a key nobody was told of over the one the others still seal to."""
    brain()
    age = fake_age()["age"]
    msg.key_init("box1", adapter=age)
    msg.key_init("box1", rotate=True, adapter=age)
    b, names = keystore.backend(), (msg.KEYSTORE_KEY, msg.KEYSTORE_KEY + "-previous", msg.SIGN_KEY)
    before, record = [b.get(n) for n in names], msgseal.key_file().read_bytes()
    linux.refuses = refused
    with pytest.raises(msg.MsgError, match="the keystore is as it was"):
        msg.key_init("box1", rotate=True, adapter=age)
    assert [b.get(n) for n in names] == before and msgseal.key_file().read_bytes() == record
    linux.refuses = ""
    msg.key_init("box1", rotate=True, adapter=age)
    assert b.get(msg.KEYSTORE_KEY + "-previous") == before[0]


def test_a_message_key_rotation_killed_midway_keeps_the_declared_key(linux, brain, brain_home):
    """A power cut between two writes: no undo ran, key.json still declares the old key."""
    brain()
    age = fake_age()["age"]
    msg.key_init("box1", adapter=age)
    b = keystore.backend()
    declared = b.get(msg.KEYSTORE_KEY)
    b.set(msg.KEYSTORE_KEY + "-previous", declared)
    b.set(msg.KEYSTORE_KEY, age.keygen("never told")[0])
    msg.key_init("box1", rotate=True, adapter=age)
    assert b.get(msg.KEYSTORE_KEY + "-previous") == declared


def test_a_device_rotation_that_cannot_be_undone_says_so(linux, brain, brain_home):
    cfg = brain()
    vault.device_init(cfg, "box1", found=fake_age())
    old = vault.device_value(cfg)
    linux.refuses = "device"
    with pytest.raises(vault.VaultError, match="the keystore is as it was"):     # the old entry never left its place
        vault.device_init(cfg, found=fake_age(), rotate=True)
    assert vault.device_value(cfg) == old and list(entries(brain_home)) == ["device.cred"]

    def cut(facts, st=None):     # the new key in place, device.json refused, then the keystore too
        linux.refuses = "device"
        raise OSError("disk full")

    linux.refuses = ""
    with pytest.MonkeyPatch.context() as m:
        m.setattr(vault, "save_device", cut)
        with pytest.raises(vault.VaultError, match="could not be put back; the key it held is still there"):
            vault.device_init(cfg, found=fake_age(), rotate=True)
    assert vault.machine_keystore().get("device-previous") == old
    linux.refuses = ""
    vault.device_init(cfg, found=fake_age(), rotate=True)     # healed, then rotated
    assert vault.machine_keystore().get("device-previous") == old


def test_the_chip_seen_but_not_used_is_refused(linux, brain, brain_home):
    """systemd seals with its host key alone, exit 0, when the chip does not answer: the entry's own header is read,
    and a key meant for the TPM2 is never kept, nor moved, under the host key."""
    linux.chip_works = False
    cfg = brain()
    with pytest.raises(vault.VaultError, match="without the TPM2"):
        vault.device_init(cfg, "box1", found=fake_age())
    assert entries(brain_home) == {} and not vault.device_file().exists()
    linux.chip_works = True
    vault.device_init(cfg, "box1", found=fake_age())
    before = entries(brain_home)
    linux.chip_works = False
    with pytest.raises(vault.VaultError, match="without the TPM2"):
        vault.device_init(cfg, found=fake_age(), rotate=True)
    assert entries(brain_home) == before


@pytest.mark.parametrize("systemd, header, sealed", [
    (259, "", "TPM2 and host key"),
    (262, "", "TPM2 and host key (pinned SRK)"),
    (263, "", "TPM2 and host key (pinned SRK)"),
    (263, PINNED_PK, "TPM2 and host key (signed PCR policy, pinned SRK)"),
    (259, "adbc4ca3efb64201ba881b6f2e4095ea", "TPM2 and host key (signed PCR policy)"),
])
def test_the_entries_systemd_seals_with_the_tpm2_are_kept_and_named(linux, brain, brain_home, systemd, header,
                                                                     sealed):
    """systemd 262 pins the TPM2's storage root key into a user's entry, under a new id: still the TPM2 and the host
    key. The brain read only the ids before 262, and refused every key it chose to put there."""
    linux.systemd, linux.header = systemd, header
    cfg = brain()
    vault.device_init(cfg, "box1", found=fake_age())
    msg.key_init("box1", adapter=fake_age()["age"])
    assert sorted(entries(brain_home)) == ["device.cred", "stream-msg.cred", "stream-sign.cred"]
    assert vault.status(cfg, fake_age())["device"]["sealed_by"] == sealed and f", {sealed}," in status_text(cfg)
    vault.device_init(cfg, found=fake_age(), rotate=True)
    assert sorted(entries(brain_home))[:2] == ["device-previous.cred", "device.cred"]


def test_a_key_made_before_systemd_262_rotates_after_it(linux, brain, brain_home):
    """An upgrade: the entry made under the id of 261 opens, and a rotation writes both under the pinned SRK's."""
    cfg = brain()
    vault.device_init(cfg, "box1", found=fake_age())
    old = vault.device_value(cfg)
    linux.forget()
    linux.systemd = 263
    b = vault.machine_keystore()
    assert b.name == "systemd-creds" and b.sealed_by("device") == "TPM2 and host key" and b.get("device") == old
    vault.device_init(cfg, found=fake_age(), rotate=True)
    assert b.get("device-previous") == old != b.get("device")
    assert b.sealed_by("device-previous") == b.sealed_by("device") == "TPM2 and host key (pinned SRK)"


def test_a_header_the_brain_does_not_know_is_refused_as_what_it_is(linux, brain, brain_home):
    """A newer systemd's id: not "without the TPM2", which may be false, and neither a first key nor a rotation is
    kept, the entry in place untouched."""
    cfg = brain()
    linux.header = "00112233445566778899aabbccddeeff"
    with pytest.raises(vault.VaultError, match="a header the brain does not know") as exc:
        vault.device_init(cfg, "box1", found=fake_age())
    assert "without the TPM2" not in str(exc.value) and "256 to 263" in str(exc.value)
    assert "entry in place" not in str(exc.value)     # there is none yet
    assert entries(brain_home) == {} and not vault.device_file().exists()
    linux.header = ""
    vault.device_init(cfg, "box1", found=fake_age())
    before = entries(brain_home)
    linux.header = "00112233445566778899aabbccddeeff"
    with pytest.raises(vault.VaultError, match="a header the brain does not know"):
        vault.device_init(cfg, found=fake_age(), rotate=True)
    b = vault.machine_keystore()
    with pytest.raises(keystore.KeystoreError, match="the entry in place left as it is"):
        b.set("device", "value-10")
    assert entries(brain_home) == before


@pytest.mark.parametrize("text", ["*!not base64\n", "", "QUJD\n"])
def test_a_file_that_is_no_header_is_unreadable_not_host_key(tmp_path, text):
    f = tmp_path / "x.cred"
    f.write_text(text, encoding="ascii")
    seal = keystore.SystemdCreds._seal(f)
    assert seal.startswith("a header the brain does not know") and not keystore.SystemdCreds._chip(seal)


def test_a_header_the_brain_does_not_know_is_kept_when_the_owner_names_the_keystore(linux, brain, brain_home,
                                                                                    monkeypatch):
    """BRAIN_KEYSTORE=systemd-creds on a systemd newer than the brain: the owner's word, as for the host key alone;
    status says it is not known, and a rotation stays under it once the variable is gone."""
    linux.systemd, linux.header = 264, "00112233445566778899aabbccddeeff"
    cfg = brain()
    with monkeypatch.context() as m:
        m.setenv("BRAIN_KEYSTORE", "systemd-creds")
        vault.device_init(cfg, "box1", found=fake_age())
    assert "a header the brain does not know (00112233445566778899aabbccddeeff)" in status_text(cfg)
    vault.device_init(cfg, found=fake_age(), rotate=True)
    assert sorted(entries(brain_home)) == ["device-previous.cred", "device.cred"]


def test_an_entry_under_no_key_at_all_is_never_kept(linux, brain, brain_home, monkeypatch):
    linux.header = "058469daf6f54324800549da0f8ea2fb"     # CRED_AES256_GCM_BY_NULL
    monkeypatch.setenv("BRAIN_KEYSTORE", "systemd-creds")
    with pytest.raises(vault.VaultError, match="no key at all"):
        vault.device_init(brain(), "box1", found=fake_age())
    assert entries(brain_home) == {}


def test_the_ids_of_a_user_s_entry_with_the_tpm2(linux):
    """The ids systemd-creds --user writes with a TPM2, as creds-util.h has them (v256 to v263): read independently
    of the table, so a typo there fails here."""
    assert {h: keystore.SystemdCreds.SEALS[h][:2] for h in (CHIP, PINNED, PINNED_PK, HOST)} == {
        CHIP: (True, True), PINNED: (True, True), PINNED_PK: (True, True), HOST: (False, True)}
    assert len(keystore.SystemdCreds.SEALS) == 15


def test_a_new_entry_replaces_the_old_one_only_once_it_opens(linux, brain_home):
    b = keystore.backend()
    b.set("device", "value-6")
    before = entries(brain_home)
    linux.opens = False
    with pytest.raises(keystore.KeystoreError) as exc:
        b.set("device", "value-7")
    assert "value-7" not in str(exc.value) and entries(brain_home) == before


def test_no_value_on_a_command_line_nor_in_an_error(linux, brain_home):
    b = keystore.backend()
    b.set("device", "value-8")
    assert b.get("device") == "value-8" and not any("value-8" in a for c in linux.calls for a in c)
    run = b.run
    b.run = lambda argv, stdin=None, timeout=30: (
        subprocess.CompletedProcess(argv, 1, "", f"refused: {stdin}\n") if "encrypt" in argv else run(argv, stdin))
    with pytest.raises(keystore.KeystoreError) as exc:
        b.set("device", "value-9")
    assert "value-9" not in str(exc.value)


def test_the_purge_holds_the_vault_s_folder_with_the_keys_in_it(linux, brain, brain_home):
    """systemd-creds keeps the keys in the vault's own folder: confirming the vault's recovery is not the keys'."""
    cfg = brain()
    vault.device_init(cfg, "box1", found=fake_age())
    msg.key_init("box1", adapter=fake_age()["age"])
    step = uninstall.store_step(brain_home / "vault", brain_home, True, {"vault"})
    assert step.action == "held" and "device, stream-msg, stream-sign" in step.line
    assert [s.action for s in uninstall.keystore_steps(cfg, {"vault"})] == ["held"]
    for confirmed in ({"vault", "keystore"}, {"all"}):
        step = uninstall.store_step(brain_home / "vault", brain_home, True, confirmed)
        assert step.action == "remove" and "stream-sign" in step.line


# --- the commands ---

def test_the_commands_name_the_keystore_and_the_failure(linux, brain, capsys, monkeypatch):
    monkeypatch.setattr(vault, "adapters", fake_age)
    root = brain().root
    assert cli.main(["--root", str(root), "vault", "device", "init", "--name", "box1"]) == 0
    assert "created in the keystore (systemd-creds)" in capsys.readouterr().out
    assert cli.main(["--root", str(root), "vault", "status"]) == 0
    assert "keystore: systemd-creds (this machine's key was created there" in capsys.readouterr().out
    linux.opens = False
    assert cli.main(["--root", str(root), "vault", "device", "init"]) == 2
    assert "could not be opened" in capsys.readouterr().err
    steps = uninstall.keystore_steps(config.load(), {"all"})
    assert [s.action for s in steps] == ["left"] and "could not be opened" in steps[0].line
