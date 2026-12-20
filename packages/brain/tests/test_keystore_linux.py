"""The keystore a Linux chooses by itself (wi-brain-vault-systemd-creds-proof): a desktop's Secret Service, else
systemd-creds with systemd 256 or later and a TPM2, else none; a key stays where it was created; an entry that does not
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
HOST, CHIP = "55b9ed1d38594d43a8319d2ebb332ac6", "ef4ac13679a9480ea7db68897f9f165d"   # systemd's creds-util.h
NO_BUS = "secret-tool: Cannot autolaunch D-Bus without X11 $DISPLAY\n"


class Linux:
    """A Linux machine: its systemd, its TPM2, its secret-tool ("" none installed, "no-service", "no-collection" a
    Secret Service with no keyring to write to, "desktop"), the programs' calls recorded."""

    def __init__(self, monkeypatch):
        self.systemd, self.tpm, self.secret_tool = 259, True, ""
        self.chip_works = True      # False: the chip is seen, the seal to it fails, systemd goes on without it
        self.opens = True           # False: an entry does not open (the TPM2 cleared, the service refuses)
        self.locked = False         # the desktop's keyring: secret-tool then says nothing, as for no entry
        self.secrets: dict[str, str] = {}
        self.calls: list[list[str]] = []
        real = shutil.which

        def which(name, *a, **k):
            here = {"systemd-creds": self.systemd, "systemd-analyze": self.systemd, "busctl": self.systemd,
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
        if argv[2] == "encrypt":      # an ordinary user's --with-key never reaches the service: it seals as it can
            head = bytes.fromhex(CHIP if self.tpm and self.chip_works else HOST)
            blob = base64.b64encode(head + bytes(16) + json.dumps([name, stdin]).encode()).decode()
            Path(argv[-1]).write_text("\n".join(blob[i:i + 69] for i in range(0, len(blob), 69)) + "\n",
                                      encoding="utf-8")
            return 0, "", ""
        if not self.opens:
            return 1, "", "Failed to unseal secret using TPM2: Operation not permitted\n"
        kept, value = json.loads(base64.b64decode(Path(argv[-2]).read_text(encoding="utf-8"))[32:])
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
