"""brain secrets (brain.appsecrets): the apps' secrets sealed in the vault, two scopes, one logged opener for launches;
brain up's stack secrets; the systemd-creds keystore (wi-brain-hub-bus-install-secrets-service)."""

import io
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from brain import appsecrets, cli, config, keystore, stacks, vault

FAKE = Path(__file__).parent / "fixtures" / "fake_age.py"
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
VALUE = b"pw-a1b2c3d4e5"   # a short test value: never a real secret's shape


def fake() -> dict:
    return {"age": vault.Age([sys.executable, str(FAKE)], [sys.executable, str(FAKE), "keygen"]),
            "gpg": vault.Gpg([])}


@pytest.fixture
def setup(tmp_path, monkeypatch, brain_home):
    """Two machines (box1 is this one) and the recovery key, the memory keystore holding box1's key, no agent
    session; adapters() answers the fake age, so the CLI runs it too."""
    root = tmp_path / "brain"
    root.mkdir()
    monkeypatch.setenv("BRAIN_CONFIG", str(root / config.FILE))
    monkeypatch.setenv("BRAIN_KEYSTORE", "memory")
    keystore.Memory.data.clear()
    for var in vault.AGENT_ENV:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(vault, "adapters", fake)
    ad = fake()["age"]
    keys = {n: ad.keygen(n) for n in ("box1", "box2", "recovery")}

    def write(names=("box1", "box2", "recovery")) -> config.Config:
        recs = {n: {"kind": "recovery" if n == "recovery" else "device", "age": keys[n][1]} for n in names}
        (root / config.FILE).write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"},
                                                    "vault": {"recipients": recs}}), encoding="utf-8")
        return config.load(root)

    vault.save_device({"name": "box1", "adapter": "age", "keystore": "memory", "public": keys["box1"][1]})
    keystore.Memory.data["device"] = keys["box1"][0]
    write.keys, write.root = keys, root
    return write


def as_machine(setup, name):
    keystore.Memory.data["device"] = setup.keys[name][0]


def test_a_machine_secret_is_sealed_to_this_machine_and_the_recovery_key_only(setup, brain_home):
    cfg = setup()
    man = appsecrets.seal(cfg, "hub-bus-garden", VALUE + b"\r\n", "machine", now=NOW, found=fake())
    assert [r["name"] for r in man["recipients"]] == ["box1", "recovery"]
    f = brain_home / "vault" / "secrets" / "hub-bus-garden.age"
    assert f.is_file() and not (setup.root / "secrets").exists()
    text = f.with_name(f.name + ".json").read_text(encoding="utf-8")
    assert VALUE.decode() not in text and "sha256" in text
    assert VALUE not in f.read_bytes()            # the fake seals in base64: the value is never there as it is
    values, missing, errors = appsecrets.open_many(cfg, ["hub-bus-garden", "nope"], caller="garden", found=fake())
    assert values == {"hub-bus-garden": VALUE.decode()} and missing == ["nope"] and not errors
    as_machine(setup, "box2")                     # another machine's key does not open it
    values, _, errors = appsecrets.open_many(cfg, ["hub-bus-garden"], found=fake())
    assert not values and "no identity matched" in errors["hub-bus-garden"]
    log = (brain_home / "vault" / "opens.jsonl").read_text(encoding="utf-8")
    assert VALUE.decode() not in log
    rows = [r for r in map(json.loads, log.splitlines()) if "action" not in r]   # the openings, not the seal
    assert [(r["name"], r["ok"], r["for"]) for r in rows] == [("hub-bus-garden", True, "garden"),
                                                              ("hub-bus-garden", False, "")]


def test_a_shared_secret_goes_to_the_brain_repo_sealed_to_every_machine(setup):
    cfg = setup()
    man = appsecrets.seal(cfg, "hub-atlas-api", VALUE, "shared", now=NOW, found=fake())
    assert sorted(r["name"] for r in man["recipients"]) == ["box1", "box2", "recovery"]
    assert (setup.root / "secrets" / "hub-atlas-api.age").is_file()
    for m in ("box1", "box2", "recovery"):
        as_machine(setup, m)
        assert appsecrets.open_many(cfg, ["hub-atlas-api"], found=fake())[0] == {"hub-atlas-api": VALUE.decode()}
    with pytest.raises(appsecrets.SecretsError, match="already a shared secret"):
        appsecrets.seal(cfg, "hub-atlas-api", VALUE, "machine", found=fake())


def test_refusals_empty_bad_names_and_floors(setup, brain_home):
    cfg = setup()
    for bad in (b"", b"\r\n", b"  \n"):
        with pytest.raises(appsecrets.SecretsError, match="empty"):
            appsecrets.seal(cfg, "x", bad, found=fake())
    for name in ("../x", "X", "", "a/b"):
        with pytest.raises(appsecrets.SecretsError, match="not a secret's name"):
            appsecrets.seal(cfg, name, VALUE, found=fake())
    with pytest.raises(appsecrets.SecretsError, match="over 65536"):
        appsecrets.seal(cfg, "x", b"a" * 65537, found=fake())
    broken = {"age": vault.Age([sys.executable, "-c", "raise SystemExit(3)"], []), "gpg": vault.Gpg([])}
    with pytest.raises(vault.VaultError, match="age: seal failed"):
        appsecrets.seal(cfg, "x", VALUE, found=broken)
    left = brain_home / "vault" / "secrets"
    assert not left.exists() or not [f for f in left.iterdir() if f.name.endswith(".part")]
    cfg = setup(("box1", "box2"))                  # no recovery key
    with pytest.raises(appsecrets.SecretsError, match="1 recipient"):
        appsecrets.seal(cfg, "x", VALUE, "machine", found=fake())
    with pytest.raises(appsecrets.SecretsError, match="recovery key"):
        appsecrets.seal(cfg, "x", VALUE, "shared", found=fake())
    assert not (brain_home / "vault" / "secrets").exists() or not list((brain_home / "vault" / "secrets").iterdir())


def test_status_shows_who_opens_and_reseal_follows_a_new_machine(setup, capsys, monkeypatch):
    cfg = setup(("box1", "recovery"))
    appsecrets.seal(cfg, "shared-one", VALUE, "shared", now=NOW, found=fake())
    appsecrets.open_many(cfg, ["shared-one"], found=fake())
    s = appsecrets.status(cfg)
    row, = s["secrets"]
    assert row["here"] and row["opened"] and not s["reseal"] and not s["errors"]
    cfg = setup()                                   # box2 enrolled
    s = appsecrets.status(cfg)
    assert s["reseal"] == ["shared-one"] and s["secrets"][0]["missing"] == ["box2"]
    assert "to re-seal: shared-one" in "\n".join(appsecrets.render_status(s))
    monkeypatch.setenv("CLAUDECODE", "1")           # the apply decrypts: the owner's terminal only
    assert cli.main(["--root", str(setup.root), "secrets", "reseal", "--apply"]) == 2
    assert "not in an agent session" in capsys.readouterr().err
    monkeypatch.delenv("CLAUDECODE")
    assert cli.main(["--root", str(setup.root), "secrets", "reseal"]) == 0
    assert "to re-seal: shared-one" in capsys.readouterr().out
    assert cli.main(["--root", str(setup.root), "secrets", "reseal", "--apply"]) == 0
    assert not appsecrets.status(cfg)["reseal"]
    as_machine(setup, "box2")
    assert appsecrets.open_many(cfg, ["shared-one"], found=fake())[0] == {"shared-one": VALUE.decode()}


def test_env_prints_json_on_a_pipe_refuses_a_console_and_runs_in_an_agent_session(setup, capsys, monkeypatch):
    cfg = setup()
    appsecrets.seal(cfg, "hub-bus-garden", VALUE, found=fake())
    monkeypatch.setenv("CLAUDECODE", "1")          # a launch an agent started: allowed, logged
    assert cli.main(["--root", str(setup.root), "secrets", "env", "--for", "garden", "HUB_BUS_PASSWORD_GARDEN=hub-bus-garden",
                     "HUB_X=hub-x"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out == {"v": 1, "values": {"HUB_BUS_PASSWORD_GARDEN": VALUE.decode()}, "missing": ["HUB_X"], "errors": {}}
    entry = json.loads((vault.vault_dir() / "opens.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert entry["agent"] == "CLAUDECODE" and entry["for"] == "garden"
    monkeypatch.setattr(appsecrets, "stdout_is_console", lambda: True)
    assert cli.main(["--root", str(setup.root), "secrets", "env", "HUB_X=hub-bus-garden"]) == 2
    captured = capsys.readouterr()
    assert "console" in captured.err and VALUE.decode() not in captured.out + captured.err
    assert appsecrets.env_pairs(["hub-bus-garden"]) == [("HUB_BUS_GARDEN", "hub-bus-garden")]
    with pytest.raises(appsecrets.SecretsError):
        appsecrets.env_pairs(["1X=hub"])


def test_seal_from_a_pipe_and_the_prompt_asks_twice_never_in_a_session(setup, capsys, monkeypatch):
    setup()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(VALUE + b"\n")))
    assert cli.main(["--root", str(setup.root), "secrets", "seal", "piped"]) == 0
    assert "sealed piped (machine) to box1, recovery" in capsys.readouterr().out
    answers = iter(["one", "two"])
    with pytest.raises(appsecrets.SecretsError, match="differ"):
        appsecrets.ask_value("x", read=lambda _p: next(answers))
    assert appsecrets.ask_value("x", read=lambda _p: "same") == b"same"
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(appsecrets.SecretsError, match="agent's session"):
        appsecrets.ask_value("x", read=lambda _p: "same")


def test_import_seals_checks_then_deletes_the_plain_file_owner_only(setup, brain_home, capsys, monkeypatch):
    cfg = setup()
    plain = brain_home / "secrets" / "hub-bus-garden"
    plain.parent.mkdir(parents=True)
    plain.write_bytes(VALUE + b"\r\n")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert cli.main(["--root", str(setup.root), "secrets", "import", "hub-bus-garden"]) == 2 and plain.exists()
    monkeypatch.delenv("CLAUDECODE")
    assert cli.main(["--root", str(setup.root), "secrets", "import", "hub-bus-garden", "missing-one"]) == 1
    out = capsys.readouterr().out
    assert "hub-bus-garden: sealed (machine); the plain file deleted" in out and "missing-one: error: no plain" in out
    assert not plain.exists()
    assert appsecrets.open_many(cfg, ["hub-bus-garden"], found=fake())[0] == {"hub-bus-garden": VALUE.decode()}


def test_the_guard_refuses_env_import_and_reseal_apply_in_a_tool_call():
    from brain import gestures
    for words in (["brain", "secrets", "env", "X=y"], ["brain", "secrets", "import", "y"],
                  ["brain", "secrets", "reseal", "--apply"]):
        g = gestures.match(words)
        assert g is not None and g.decrypts, words
    assert gestures.match(["brain", "secrets", "status"]) is None
    assert gestures.match(["brain", "secrets", "reseal"]) is None
    assert gestures.match(["brain", "secrets", "seal", "x"]) is None


def test_a_stack_passes_its_secrets_into_its_start_only(setup, monkeypatch, tmp_path, capsys):
    cfg = setup()
    appsecrets.seal(cfg, "hub-bus-focus", VALUE, found=fake())
    with pytest.raises(stacks.StackError, match="not an environment variable"):
        stacks._secrets({"1A": "x"}, "stack s")
    with pytest.raises(stacks.StackError, match="not a secret's name"):
        stacks._secrets({"A": "../x"}, "stack s")
    with pytest.raises(stacks.StackError, match="a mapping"):
        stacks._secrets(["A"], "stack s")
    s = stacks.Stack("focus", "p", [sys.executable, "-c", "pass"], detach=True, cwd=tmp_path,
                     secrets={"HUB_BUS_PASSWORD": "hub-bus-focus", "HUB_OTHER": "nowhere"})
    got = {}
    monkeypatch.setattr(stacks, "_spawn", lambda argv, cwd, env=None: got.update(env or {}))
    assert stacks._start(s, 1e9) == ""
    assert got == {"HUB_BUS_PASSWORD": VALUE.decode()}
    assert "secret nowhere (HUB_OTHER) is sealed nowhere" in capsys.readouterr().err
    s.detach = False
    ran = {}
    monkeypatch.setattr(stacks, "_run", lambda argv, cwd, timeout, env=None: (ran.update(env or {}) or 0, ""))
    assert stacks._start(s, stacks._clock() + 30) == ""
    assert ran == {"HUB_BUS_PASSWORD": VALUE.decode()}


def test_systemd_creds_keeps_the_value_off_the_command_line(brain_home, monkeypatch):
    calls = []

    def run(argv, stdin=None):
        calls.append((argv, stdin))
        if argv[2] == "encrypt":
            Path(argv[-1]).write_text("sealed", encoding="utf-8")
            return subprocess.CompletedProcess(argv, 0, "", "")
        return subprocess.CompletedProcess(argv, 0, "AGE-SECRET-KEY-1FAKE\n", "")

    b = keystore.SystemdCreds()
    monkeypatch.setattr(b, "run", run)
    assert b.get("device") is None
    b.set("device", "AGE-SECRET-KEY-1FAKE")
    argv, stdin = calls[0]           # the next call opens the new entry, before it is kept
    assert argv[:5] == ["systemd-creds", "--user", "encrypt", "--with-key=auto", "--name=device"]
    assert stdin == "AGE-SECRET-KEY-1FAKE" and not any("AGE-SECRET" in a for a in argv)
    assert (brain_home / "vault" / "creds" / "device.cred").is_file()
    assert b.get("device") == "AGE-SECRET-KEY-1FAKE"
    assert calls[-1][0][:4] == ["systemd-creds", "--user", "decrypt", "--name=device"]
    with pytest.raises(keystore.KeystoreError):
        b.file("../x")
    assert b.delete("device") and not b.delete("device")
    assert keystore.make("systemd-creds").name == "systemd-creds"


# The review of the first draft (2026-12-09): each finding fixed keeps its test.

def test_a_machine_secret_needs_this_machine_s_own_device_key(setup):
    ad = fake()["age"]
    hw = ad.keygen("hw")
    cfg = setup(("box2", "recovery"))
    data = json.loads((setup.root / config.FILE).read_text(encoding="utf-8"))
    data["vault"]["recipients"]["yubi"] = {"kind": "hardware", "age": hw[1]}   # recovery + hardware meet the floor
    (setup.root / config.FILE).write_text(json.dumps(data), encoding="utf-8")
    cfg = config.load(setup.root)
    with pytest.raises(appsecrets.SecretsError, match="own device key"):
        appsecrets.seal(cfg, "x", VALUE, "machine", found=fake())


def test_each_seal_is_logged_with_whether_it_replaced_a_value(setup, brain_home):
    cfg = setup()
    appsecrets.seal(cfg, "k", VALUE, found=fake())
    appsecrets.seal(cfg, "k", VALUE + b"2", found=fake())
    rows = [json.loads(x) for x in (brain_home / "vault" / "opens.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(r["action"], r["replaced"]) for r in rows] == [("seal", False), ("seal", True)]
    assert VALUE.decode() not in json.dumps(rows)


def test_a_name_in_both_scopes_is_refused_at_a_launch_and_named_by_status(setup):
    cfg = setup()
    appsecrets.seal(cfg, "dup", VALUE, "shared", found=fake())
    appsecrets.seal(cfg, "dup", VALUE, "machine", found=fake(), resealing=True)   # as a pull would bring it
    values, _, errors = appsecrets.open_many(cfg, ["dup"], found=fake())
    assert not values and "both scopes" in errors["dup"]
    assert any("dup: sealed in both scopes" in e for e in appsecrets.status(cfg)["errors"])


def test_a_rotated_device_key_is_still_here_and_asks_a_reseal(setup):
    cfg = setup()
    appsecrets.seal(cfg, "m", VALUE, found=fake())
    new = fake()["age"].keygen("box1-new")
    data = json.loads((setup.root / config.FILE).read_text(encoding="utf-8"))
    data["vault"]["recipients"]["box1"]["age"] = new[1]
    (setup.root / config.FILE).write_text(json.dumps(data), encoding="utf-8")
    row, = appsecrets.status(config.load(setup.root))["secrets"]
    assert row["here"] and row["missing"] == ["box1"]


def test_a_stack_given_secrets_never_shows_its_failed_start_s_output(setup, monkeypatch, tmp_path):
    cfg = setup()
    appsecrets.seal(cfg, "hub-bus-x", VALUE, found=fake())
    s = stacks.Stack("x", "p", [sys.executable, "-c", "pass"], cwd=tmp_path, secrets={"PW": "hub-bus-x"})
    monkeypatch.setattr(stacks, "_run", lambda argv, cwd, timeout, env=None: (1, f"Error: {(env or {}).get('PW')}"))
    why = stacks._start(s, stacks._clock() + 30)
    assert why.startswith("start exited 1") and VALUE.decode() not in why and "not shown" in why


def test_a_keystore_error_starts_the_stack_without_its_secrets(setup, monkeypatch, tmp_path, capsys):
    setup()
    s = stacks.Stack("x", "p", [sys.executable, "-c", "pass"], detach=True, cwd=tmp_path, secrets={"PW": "y"})

    def broken(*a, **k):
        raise keystore.KeystoreError("no keystore")

    monkeypatch.setattr(appsecrets, "open_many", broken)
    got = {}
    monkeypatch.setattr(stacks, "_spawn", lambda argv, cwd, env=None: got.update(started=True, env=env))
    assert stacks._start(s, 1e9) == "" and got == {"started": True, "env": None}
    assert "did not open" in capsys.readouterr().err
