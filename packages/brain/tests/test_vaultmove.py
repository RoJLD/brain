"""The vault's keys of one class, and their move to post-quantum together (brain.vault.mix, brain.vaultmove;
wi-brain-vault-pq-recipients), with the fake age: no real key is made or read."""

import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from brain import appsecrets, cli, config, gestures, keystore, rotation, spool, vault, vaultmove
from brain.msgseal import post_quantum

FAKE = Path(__file__).parent / "fixtures" / "fake_age.py"
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
VALUE = b"pw-a1b2c3d4e5"   # a short test value: never a real secret's shape
STORES = {"ledger": {"class": "sealed", "paths": ["$BRAIN_HOME/ledger"], "to": ["offsite"]}}


def fake() -> dict:
    return {"age": vault.Age([sys.executable, str(FAKE)], [sys.executable, str(FAKE), "keygen"]),
            "gpg": vault.Gpg([])}


class Killed(BaseException):
    """The process gone between two writes: no handler of the engine's catches it as an error."""


@pytest.fixture
def lab(tmp_path, monkeypatch, brain_home):
    """One machine (box1) and the paper recovery key, classic, in the memory keystore; no agent session; the fake age
    for the CLI too. ``lab(**recipients)`` writes config.json (a name: its (kind, public key)) and loads it."""
    root = tmp_path / "brain"
    root.mkdir()
    monkeypatch.setenv("BRAIN_CONFIG", str(root / config.FILE))
    monkeypatch.setenv("BRAIN_KEYSTORE", "memory")
    monkeypatch.delenv("FAKE_AGE_VERSION", raising=False)
    keystore.Memory.data.clear()
    for var in vault.AGENT_ENV:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(vault, "adapters", fake)
    (brain_home / "ledger").mkdir(parents=True)
    (brain_home / "ledger" / "events.jsonl").write_text('{"e": 1}\n', encoding="utf-8")
    ad = fake()["age"]

    class Lab:
        def __init__(self):
            self.root, self.age = root, ad
            self.old = {n: ad.keygen(n) for n in ("box1", "recovery")}     # (secret, public), classic
            self.paper = ad.keygen("paper", pq=True)                       # the owner's new paper key
            self.said: list[str] = []

        def config(self, extra: dict | None = None, **vault_extra) -> config.Config:
            recs = {"box1": {"kind": "device", "age": self.old["box1"][1], "host": "box1"},
                    "recovery": {"kind": "recovery", "age": self.old["recovery"][1], "why": "paper"}, **(extra or {})}
            data = {"v": 1, "identity": {"owner": "Ada"}, "classes": {"stores": STORES},
                    "vault": {"recipients": recs, **vault_extra}}
            (root / config.FILE).write_text(json.dumps(data), encoding="utf-8")
            return config.load(root)

        def here(self, name: str = "box1", pair=None) -> None:
            secret, public = pair or self.old[name]
            keystore.Memory.data["device"] = secret
            vault.save_device({"name": name, "adapter": "age", "keystore": "memory", "public": public})

        def fill(self, cfg) -> None:
            vault.seal(cfg, "ledger", now=NOW, found=fake())
            appsecrets.seal(cfg, "hub-bus-garden", VALUE, "machine", now=NOW, found=fake())
            appsecrets.seal(cfg, "weather-api", VALUE, "shared", now=NOW, found=fake())

        def run(self, typed=None, keys=None) -> bool:
            asked = iter([self.paper[0]] if typed is None else typed)
            return vaultmove.apply(config.load(root), keys, fake(), read=lambda prompt: next(asked), now=NOW,
                                   say=self.said.append)

        def opens_all(self, tmp: Path) -> None:
            cfg = config.load(root)
            (f, _), = rotation.sealed_files()
            vault.open_sealed(cfg, f, tmp, found=fake())
            assert (tmp / "ledger" / "events.jsonl").read_text(encoding="utf-8") == '{"e": 1}\n'
            values, missing, errors = appsecrets.open_many(cfg, ["hub-bus-garden", "weather-api"], found=fake())
            assert values == dict.fromkeys(("hub-bus-garden", "weather-api"), VALUE.decode()) and not missing + [*errors]

    it = Lab()
    it.here()
    return it


def brain(lab, words: list[str]) -> int:
    return cli.main(["--root", str(lab.root), *words])


def recipients_in(f: Path) -> list[str]:
    """The public keys the fake age sealed a file to."""
    return f.read_bytes().split(b"\n--\n")[0].decode().splitlines()[1:]


def sealed_now(lab, brain_home) -> dict[str, bytes]:
    return {str(f): f.read_bytes() for d in (brain_home / "vault" / "sealed", brain_home / "vault" / "secrets",
                                             lab.root / "secrets") for f in d.rglob("*") if f.is_file()}


# --- one class: sealing works in both, a mix is refused by name before anything is written ---
@pytest.mark.parametrize("pq", [False, True])
def test_a_vault_of_one_class_seals_and_opens(lab, tmp_path, pq):
    pairs = {n: lab.age.keygen(n, pq=pq) for n in ("box1", "recovery")}
    assert all(post_quantum(p) is pq for _, p in pairs.values())
    lab.old = pairs
    lab.here()
    cfg = lab.config()
    lab.fill(cfg)
    lab.opens_all(tmp_path / "out")
    assert vault.status(cfg)["key_class"] == ("post-quantum" if pq else "classic") and rotation.mixes(cfg) == []


def test_every_sealing_path_refuses_a_mix_by_name_and_writes_nothing(lab, brain_home, capsys):
    """The vault's seal, the apps' secrets (both scopes), the spool and both re-seals: each refuses, names the key to
    change, and leaves the disk as it was."""
    lab.fill(lab.config())
    before = sealed_now(lab, brain_home)
    cfg = lab.config({"box2": {"kind": "device", "age": lab.age.keygen("box2", pq=True)[1]}})
    named = "refuses to mix.*post-quantum: box2; classic: box1, recovery.*To change: box2 "
    with pytest.raises(vault.VaultError, match=named):
        vault.seal(cfg, "ledger", found=fake())
    with pytest.raises(vault.VaultError, match=named):
        appsecrets.seal(cfg, "weather-api", b"new", "shared", found=fake())
    with pytest.raises(spool.SpoolError, match=named):
        spool.put(cfg, "ledger", found=fake())
    assert all("refuses to mix" in p["error"] for p in rotation.reseal(cfg, True, found=fake()))
    assert all("refuses to mix" in p["error"] for p in appsecrets.reseal(cfg, True, found=fake()))
    assert sealed_now(lab, brain_home) == before and not list((brain_home / "spool").rglob("*.age*"))
    assert appsecrets.seal(cfg, "mine", b"v", "machine", found=fake())["name"] == "mine"   # box1 and recovery alone
    assert brain(lab, ["vault", "seal", "ledger"]) == 2 and "To change: box2" in capsys.readouterr().err
    assert vault.health(cfg, found=fake()) == 1 and "refuses to mix" in capsys.readouterr().out
    assert any("refuses to mix" in e for e in vault.check(cfg=cfg))   # brain check refuses the pull request
    with pytest.raises(vault.VaultError, match="refuses to mix.*nothing sealed"):   # the last door, for any caller
        fake()["age"].encrypt([lab.old["box1"][1], lab.paper[1]], "-o", str(lab.root / "x.age"), stdin=b"x")
    assert not (lab.root / "x.age").exists()


def test_the_key_to_change_is_the_one_unlike_the_recovery_key(lab):
    cfg = lab.config({"recovery": {"kind": "recovery", "age": lab.paper[1]}})
    assert "To change: box1 (" in rotation.mixes(cfg)[0]
    assert vault.vault_class(list(vault.recipients(cfg)[0].values())) == "post-quantum"


def test_a_mix_never_falls_back_to_gpg(lab):
    recs = [vault.Recipient("box1", "device", lab.old["box1"][1], "k.asc"),
            vault.Recipient("recovery", "recovery", lab.paper[1], "k.asc")]
    gpg = vault.Gpg(["gpg"])
    with pytest.raises(vault.VaultError, match="refuses to mix"):
        vault.pick(lab.config(), recs, found={"age": fake()["age"], "gpg": gpg})
    assert vault.pick(lab.config(), recs, "gpg", {"age": fake()["age"], "gpg": gpg}) is gpg


def test_recipient_add_refuses_the_key_that_would_stop_every_seal(lab):
    cfg = lab.config()
    text = cfg.file.read_text(encoding="utf-8")
    for name, replace in (("box2", False), ("box1", True)):
        with pytest.raises(vault.VaultError, match="every seal would stop.*reseal --pq"):
            vault.recipient_add(cfg, name, "device", age=lab.paper[1], write=True, replace=replace)
    assert cfg.file.read_text(encoding="utf-8") == text
    mixed = lab.config({"box2": {"kind": "device", "age": lab.paper[1]}})   # a mix already there can be mended
    vault.recipient_add(mixed, "box2", "device", age=lab.age.keygen("box2")[1], write=True, replace=True)
    assert rotation.mixes(config.load()) == []


# --- a device key of the vault's class, whatever age makes by default ---
@pytest.mark.parametrize("version", ["1.2.1", "1.3.2", "1.4.0"])
def test_a_device_key_is_of_the_vaults_class_on_every_age(lab, monkeypatch, version):
    monkeypatch.setenv("FAKE_AGE_VERSION", version)
    new = vault.device_init(lab.config(), found=fake(), rotate=True)
    assert not post_quantum(new["public"])
    keystore.Memory.data.clear()
    vault.device_file().unlink()
    pq = lab.config({"box1": {"kind": "device", "age": lab.paper[1]},
                     "recovery": {"kind": "recovery", "age": lab.age.keygen("r")[1] if version == "1.4.0"
                                  else "age1pq1" + "q" * 40}})
    if version == "1.2.1":
        with pytest.raises(vault.VaultError, match="makes no post-quantum key: install age 1.3"):
            vault.device_init(pq, "box3", found=fake())
        assert keystore.Memory.data == {}
    else:
        assert post_quantum(vault.device_init(pq, "box3", found=fake())["public"])


def test_a_keygen_of_the_wrong_class_is_not_kept(lab):
    stubborn = vault.Age(lab.age.cmd, [sys.executable, str(FAKE), "keygen", "-pq=false"])
    stubborn._class_flag = lambda pq: []
    with pytest.raises(vault.VaultError, match="made a classic key, not a post-quantum one: not kept"):
        stubborn.keygen("x", pq=True)


# --- the warnings, before anything breaks ---
def test_health_warns_before_age_breaks_the_vault(lab, monkeypatch, capsys):
    cfg = lab.config()
    vault.canary(cfg, found=fake())
    said = {}
    for v in ("1.3.2", "1.4.0"):
        monkeypatch.setenv("FAKE_AGE_VERSION", v)
        assert vault.health(cfg, found=fake()) == 0
        said[v] = capsys.readouterr().out
    assert "post-quantum" not in said["1.3.2"]
    assert "warning: age 1.4 makes post-quantum keys by default" in said["1.4.0"] and "reseal --pq" in said["1.4.0"]
    steps = vault.next_steps(vault.status(cfg, fake()))
    assert any("one sitting: brain vault reseal --pq" in x for x in steps)
    pq = {n: {"kind": k, "age": lab.age.keygen(n, pq=True)[1]} for n, k in (("box1", "device"), ("recovery", "recovery"))}
    cfg = lab.config(pq)
    monkeypatch.setenv("FAKE_AGE_VERSION", "1.2.1")
    vault.health(cfg, found=fake())
    assert "warning: age 1.2 knows no post-quantum key and this vault has them" in capsys.readouterr().out
    with pytest.raises(vault.VaultError, match="needs age 1.3 or later"):
        vault.seal(cfg, "ledger", found=fake())


def test_an_age_that_tells_no_version_warns_of_nothing(lab):
    rage = vault.Age([sys.executable, "-c", "print('rage 0.11.1')"])
    assert rage.version() is None and vault.Age([]).version() is None
    assert vault.pq_warning({"age_version": "", "key_class": "classic"}) == ""


# --- the move ---
def test_the_plan_reads_only_in_any_session(lab, brain_home, monkeypatch, capsys):
    lab.fill(lab.config())
    vault.load_state()
    before, keys = sealed_now(lab, brain_home), dict(keystore.Memory.data)
    text = (lab.root / config.FILE).read_text(encoding="utf-8")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert brain(lab, ["vault", "reseal", "--pq"]) == 0
    out = capsys.readouterr().out
    assert "1. [to do] this machine's device key (box1)" in out and "age-keygen -pq" in out and "plan only" in out
    assert "secret hub-bus-garden" in out and "forget-previous" in out
    assert brain(lab, ["vault", "reseal", "--pq", "--apply"]) == 2
    assert "human act" in capsys.readouterr().err
    assert sealed_now(lab, brain_home) == before and keystore.Memory.data == keys
    assert (lab.root / config.FILE).read_text(encoding="utf-8") == text


def test_the_guard_refuses_the_move_in_an_agents_tool_call():
    g = gestures.match(["brain", "vault", "reseal", "--pq", "--apply"])
    assert g is not None and g.decrypts and gestures.match(["brain", "vault", "reseal", "--pq"]) is None


def test_one_sitting_moves_every_key_and_every_sealed_file(lab, brain_home, tmp_path):
    lab.fill(lab.config())
    old_secret = keystore.Memory.data["device"]
    assert lab.run() is True
    cfg = config.load(lab.root)
    recs, errors = vault.recipients(cfg)
    assert not errors and all(post_quantum(r.age) for r in recs.values())
    assert recs["recovery"].age == lab.paper[1] and recs["recovery"].why == "paper" and recs["box1"].host == "box1"
    assert recs["box1"].age == vault.device()["public"]
    lab.opens_all(tmp_path / "out")
    for f in [f for f, _ in rotation.sealed_files()] + [f for _, f in appsecrets._files(cfg)]:
        assert sorted(recipients_in(f)) == sorted(r.age for r in recs.values())   # one age file, no old key in it
    assert vault.drilled_at(vault.load_state(), "recovery", recs["recovery"].fingerprint(cfg.root))
    said = "\n".join(lab.said)
    assert lab.paper[0] not in said and keystore.Memory.data["device"] not in said and old_secret not in said
    assert keystore.Memory.data["device-previous"] == old_secret      # no key is deleted by the move
    assert [s for s, _ in vaultmove.plan(cfg, found=fake())] == ["done"] * 5 + ["to do"]
    with pytest.MonkeyPatch.context() as m:                           # cut between the keystore and device.json
        m.setattr(vault, "save_device", lambda *a: (_ for _ in ()).throw(Killed()))
        with pytest.raises(Killed):
            rotation.forget_previous(cfg, found=fake())
    rotation.forget_previous(cfg, found=fake())
    assert "device-previous" not in keystore.Memory.data and "previous" not in vault.device()
    assert all(s == "done" for s, _ in vaultmove.plan(cfg, found=fake()))
    lab.opens_all(tmp_path / "after")
    assert lab.run(typed=[]) is True                                  # nothing left: nothing asked


CUTS = {   # where the process dies, and whether config.json already declares the new keys then
    "before device.json": ("brain.vault.save_device", False),
    "after the device key": ("brain.vaultmove._papers", False),
    "before the trial seal": ("brain.vaultmove._prove", False),
    "before the declaration": ("brain.vaultmove._declare", False),
    "after the declaration": ("brain.vault.canary", True),
    "before the drill": ("brain.vault.drill", True),
    "before the sealed files": ("brain.rotation.reseal", True),
    "before the secrets": ("brain.appsecrets.reseal", True),
}


@pytest.mark.parametrize("cut", CUTS)
def test_a_run_cut_anywhere_keeps_everything_open_and_resumes(lab, tmp_path, monkeypatch, cut):
    """Killed between two writes: config.json never holds a mix, all that is sealed still opens here, and the same
    command finishes."""
    lab.fill(lab.config())
    target, declared = CUTS[cut]

    def die(*args, **kwargs):
        raise Killed
    with monkeypatch.context() as m:
        if cut == "before device.json":
            m.setattr(vault, "_undo", lambda *a: None)   # a power cut undoes nothing
        m.setattr(target, die)
        with pytest.raises(Killed):
            lab.run()
    cfg = config.load(lab.root)
    assert rotation.mixes(cfg) == []
    assert all(post_quantum(r.age) is declared for r in vault.recipients(cfg)[0].values())
    lab.opens_all(tmp_path / "cut")
    assert lab.run() is True                                          # asked again only if it has to be
    lab.opens_all(tmp_path / "done")
    assert all(s == "done" for s, _ in vaultmove.plan(config.load(lab.root), found=fake())[:-1])
    rotation.forget_previous(config.load(lab.root), found=fake())
    lab.opens_all(tmp_path / "after")


def test_a_run_cut_between_two_files_resumes_at_the_next(lab, tmp_path, monkeypatch):
    lab.fill(lab.config())
    real, n = os.replace, []

    def second(src, dst):
        if str(dst).endswith(".age") and "secrets" in str(dst):
            n.append(dst)
            if len(n) == 2:
                raise Killed
        return real(src, dst)
    with monkeypatch.context() as m:
        m.setattr(os, "replace", second)
        with pytest.raises(Killed):
            lab.run()
    lab.opens_all(tmp_path / "cut")
    assert len(appsecrets.status(config.load(lab.root))["reseal"]) == 1
    assert lab.run(typed=[]) is True
    lab.opens_all(tmp_path / "done")


def test_an_old_copy_is_kept_when_the_new_one_does_not_open(lab, brain_home, tmp_path, monkeypatch):
    lab.fill(lab.config())
    before = sealed_now(lab, brain_home)
    real = vault.Age.encrypt

    def spoiled(self, keys, *args, stdin=None):
        real(self, keys, *args, stdin=stdin)
        out = Path(args[args.index("-o") + 1])
        if out.name.endswith(".age.part"):
            out.write_bytes(out.read_bytes().split(b"\n--\n")[0] + b"\n--\nd3Jvbmc=")
    with monkeypatch.context() as m:
        m.setattr(vault.Age, "encrypt", spoiled)
        assert lab.run() is False
    assert sum("the old one is kept" in s for s in lab.said) == 3 and "3 left as they were" in lab.said[-1]
    assert sealed_now(lab, brain_home) == before
    with pytest.raises(vault.VaultError, match="sealed file.*reseal --apply first"):
        rotation.forget_previous(config.load(lab.root), found=fake())   # the key that opens them stays
    lab.opens_all(tmp_path / "kept")
    assert lab.run(typed=[]) is True


def test_forget_previous_waits_for_the_apps_secrets_too(lab, monkeypatch):
    cfg = lab.config()
    appsecrets.seal(cfg, "hub-bus-garden", VALUE, "machine", found=fake())
    with monkeypatch.context() as m:
        m.setattr(appsecrets, "reseal", lambda *a, **k: [{"name": "hub-bus-garden", "error": "locked"}])
        assert lab.run() is False
    with pytest.raises(vault.VaultError, match="1 app secret.*hub-bus-garden.*secrets reseal --apply"):
        rotation.forget_previous(config.load(lab.root), found=fake())
    assert "device-previous" in keystore.Memory.data


def test_a_wrong_paper_key_changes_nothing_but_the_device_key(lab, brain_home):
    lab.fill(lab.config())
    before, text = sealed_now(lab, brain_home), (lab.root / config.FILE).read_text(encoding="utf-8")
    device = None
    for typed, why in ((lab.old["recovery"][0], "that is a classic key"), (lab.paper[1], "that is the public key"),
                       ("nonsense", "not an age secret key"),
                       (lab.paper[0].replace("FAKE", "FAXE"), "does not read that line as a key \\(a letter off")):
        with pytest.raises(vault.VaultError, match=why):
            lab.run(typed=[typed])
        device = device or vault.device()["public"]
        assert vault.device()["public"] == device                     # one new device key, not one per try
        assert (lab.root / config.FILE).read_text(encoding="utf-8") == text
    with pytest.raises(vault.VaultError, match="already holds this key"):
        lab.run(typed=[keystore.Memory.data["device"]])               # the device key typed as the paper's
    assert sealed_now(lab, brain_home) == before
    assert lab.run() is True


def test_two_machines_the_second_gives_its_key_then_finishes_on_its_own(lab, brain_home, tmp_path, monkeypatch):
    """box2 makes its key and stops; box1 declares all of them; box2, with the merged config.json, re-seals its own."""
    box2 = lab.age.keygen("box2")
    cfg = lab.config({"box2": {"kind": "device", "age": box2[1]}})
    lab.fill(cfg)
    assert lab.run(typed=[]) is False                                 # no paper asked while a key is missing
    assert "waits on the key of box2" in lab.said[1] and lab.said[-1].startswith("box1=age1pq1")
    assert ("waits", True) in [(s, "box2" in w) for s, w in vaultmove.plan(cfg, found=fake())]
    vault.canary(cfg, found=fake())                                   # while it waits: green, and the way out named
    out = io.StringIO()
    vault.health(cfg, found=fake(), out=out)
    assert "FAIL" not in out.getvalue()
    steps = " ".join(vault.next_steps(vault.status(cfg, fake())))
    assert "finish the move" in steps and "reseal --pq --apply" in steps and "recipient add" not in steps
    one = (dict(keystore.Memory.data), vault.device_file().read_text(encoding="utf-8"))

    home2 = tmp_path / "home2"                                        # box2, its own home and keystore
    with monkeypatch.context() as m:
        m.setenv("BRAIN_HOME", str(home2))
        keystore.Memory.data.clear()
        lab.here("box2", box2)
        appsecrets.seal(cfg, "hub-bus-pond", VALUE, "machine", found=fake())
        assert lab.run(typed=[]) is False
        given = vaultmove.parse_keys([lab.said[-1]])
        two = dict(keystore.Memory.data)
    keystore.Memory.data.clear()
    keystore.Memory.data.update(one[0])
    assert lab.run(keys=given) is True
    recs = vault.recipients(config.load(lab.root))[0]
    assert recs["box2"].age == given["box2"]
    with monkeypatch.context() as m:
        m.setenv("BRAIN_HOME", str(home2))
        keystore.Memory.data.clear()
        keystore.Memory.data.update(two)
        assert lab.run() is True                                      # its own drill, its own secrets
        values, _, errors = appsecrets.open_many(config.load(lab.root), ["hub-bus-pond", "weather-api"], found=fake())
        assert len(values) == 2 and not errors
        rotation.forget_previous(config.load(lab.root), found=fake())


def test_what_the_move_refuses_before_touching_anything(lab, monkeypatch):
    before, pq = dict(keystore.Memory.data), lab.age.keygen("x", pq=True)[1]
    cfg = lab.config()

    def refused(why, cfg=cfg, keys=None):
        with pytest.raises(vault.VaultError, match=why):
            vaultmove.apply(cfg, keys, fake(), read=lambda p: pytest.fail("asked a key"))
        assert keystore.Memory.data == before
    refused("no such recipient", keys={"nope": pq})
    refused("typed from its paper", keys={"recovery": pq})
    refused("makes its own key", keys={"box1": pq})
    refused("has no age key for heir", cfg=lab.config({"heir": {"kind": "person", "gpg": "README.md"}})
            if (lab.root / "README.md").write_text("-----BEGIN PGP PUBLIC KEY BLOCK-----") else None)
    refused("seals with gpg", cfg=lab.config(adapter="gpg"))
    refused("not this machine's", cfg=lab.config({"box1": {"kind": "device", "age": pq}}))
    refused("does not declare this machine's key", cfg=lab.config({"box1": {"kind": "device",
                                                                            "age": lab.age.keygen("y")[1]}}))
    lab.config()
    monkeypatch.setenv("FAKE_AGE_VERSION", "1.2.1")
    refused("install age 1.3 or later", cfg=config.load(lab.root))
    for bad in ("box2", "box2=age1classic00000000000000000000", "box2=nothing"):
        with pytest.raises(vault.VaultError, match="NAME=age1pq1"):
            vaultmove.parse_keys([bad])
    with pytest.raises(vault.VaultError, match="private key") as exc:
        vaultmove.parse_keys([f"box2={lab.paper[0]}"])
    assert lab.paper[0] not in str(exc.value)


def test_one_key_never_stands_for_two_holders(lab):
    two = [lab.age.keygen(n) for n in ("box2", "box3")]
    cfg = lab.config({f"box{i}": {"kind": "device", "age": p} for i, (_, p) in enumerate(two, 2)})
    assert lab.run(typed=[]) is False
    k, mine = lab.age.keygen("k", pq=True)[1], vault.device()["public"]
    for keys in ({"box2": k, "box3": k}, {"box2": mine}):
        with pytest.raises(vault.VaultError, match="already holds this key"):
            vaultmove.plan(cfg, keys, fake())


def test_an_old_device_json_put_back_never_costs_the_declared_key(lab):
    lab.config()
    old = vault.device_file().read_text(encoding="utf-8")
    assert lab.run() is True
    secret = keystore.Memory.data["device"]
    vault.device_file().write_text(old, encoding="utf-8")
    with pytest.raises(vault.VaultError, match="last rotation is not finished"):
        vault.device_init(config.load(lab.root), found=fake(), rotate=True)
    assert keystore.Memory.data["device"] == secret


def test_a_locked_file_is_its_own_error_and_clear_copies_are_swept(lab, brain_home, monkeypatch):
    lab.fill(lab.config())
    left = brain_home / "vault" / "tmp" / f"{rotation.CLEAR}killed"
    left.mkdir(parents=True)
    (left / "plain").write_text("clear", encoding="utf-8")
    real = os.replace

    def locked(src, dst):
        if str(dst).endswith(".tar.gz.age"):
            raise PermissionError(13, "used by another process")
        return real(src, dst)
    with monkeypatch.context() as m:
        m.setattr(os, "replace", locked)
        assert lab.run() is False
    assert any("PermissionError" in s for s in lab.said) and "1 left as they were" in lab.said[-1]
    assert not left.exists() and appsecrets.status(config.load(lab.root))["reseal"] == []
    assert lab.run(typed=[]) is True


def test_the_recovery_keys_command_follows_the_device_key_then_a_gpg_vault_is_no_mix(lab):
    none = {"key_class": "", "device": {"adapter": "age", "public": lab.paper[1]}, "age_version": "1.3"}
    assert vault.keygen_command(none) == "age-keygen -pq"
    none.update(device={"adapter": "age", "public": lab.old["box1"][1]}, age_version="1.4")
    assert vault.keygen_command(none) == "age-keygen -pq=false"
    (lab.root / "k.asc").write_text("-----BEGIN PGP PUBLIC KEY BLOCK-----", encoding="utf-8")
    cfg = lab.config({"recovery": {"kind": "recovery", "age": lab.paper[1], "gpg": "k.asc"},
                      "heir": {"kind": "person", "gpg": "k.asc"}})
    assert rotation.mixes(cfg) == []                                  # age is not the one that seals it


def test_a_config_changed_meanwhile_is_not_overwritten(lab):
    lab.config()
    m = vaultmove.Move(config.load(lab.root), None, fake())
    other = lab.config({"box2": {"kind": "device", "age": lab.age.keygen("box2")[1]}})
    text = other.file.read_text(encoding="utf-8")
    with pytest.raises(vault.VaultError, match="changed meanwhile"):
        vaultmove._declare(m, {"box1": lab.paper[1]})
    assert other.file.read_text(encoding="utf-8") == text


def test_the_cli_runs_the_sitting_from_a_piped_terminal(lab, monkeypatch, capsys):
    lab.fill(lab.config())
    monkeypatch.setattr(sys, "stdin", io.StringIO(lab.paper[0] + "\n"))
    assert brain(lab, ["vault", "reseal", "--pq", "--apply"]) == 0
    out = capsys.readouterr().out
    assert "from the paper, not from the screen" in out and "forget-previous" in out and lab.paper[0] not in out
    for bad in (["--key", "box2=x"], ["--pq", "ledger"], ["--pq", "--identity", "-"]):
        assert brain(lab, ["vault", "reseal", *bad]) == 2


def test_a_secret_never_leaves_its_recovery_key_for_one_not_drilled(lab):
    cfg = lab.config()
    appsecrets.seal(cfg, "hub-bus-garden", VALUE, "machine", found=fake())
    new = lab.age.keygen("paper2")
    cfg = lab.config({"recovery": {"kind": "recovery", "age": new[1]}})
    (row,) = appsecrets.reseal(cfg, True, found=fake())
    assert "never drilled" in row["error"]
    vault.canary(cfg, found=fake())
    vault.drill(cfg, "recovery", found=fake(), ident=new[0])
    (row,) = appsecrets.reseal(cfg, True, found=fake())
    assert row["done"]
