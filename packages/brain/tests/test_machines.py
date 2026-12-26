"""brain machines: the machines a read project declares, pinned at a commit and given by a closed list of fields
(wi-brain-inventory-providers; brain.machines; docs/machines.md). The file read here is made up: an orchard's machines,
with everything that must never come out of it."""

import json
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from brain import cli, config, contracts, graph, machines, paths, projects, schema, tiers

FIXTURES = Path(__file__).parent / "fixtures" / "formats" / "machines" / "v1"
FILE = "site/machines.yaml"
MACHINES = """\
version: 3
defaults: {gateway: 192.0.2.1}
machines:
  pear:
    other_names: [old-pear, PEAR]
    kind: compute
    job: worker
    extra_jobs: [builder, 'cache at /srv/cache', worker]
    ip: 192.0.2.17
    mac: '02:00:5e:10:00:01'
    login: gardener
    box:
      make: Acme Orchard 5
      serial: QX7RT42
      cpu: Acme(R) Core 7 CPU @ 2.40GHz
      threads: 16
      ram: 32
      card: {maker: acme, name: A-900, vram: 16, uuid: 0f8fad5b-d9cb-469f-a165-70867728950e}
      disks:
        - {size: 1000, serial: S3Z9NB0K123456, path: /dev/sda}
        - {size: 2000}
    system: {name: linux, flavour: ubuntu, version: 24.04, arch: amd64}
    area: home
    stage: staging
    plan:
      name: pear-2
      when: 2026-12-01
      jobs: [control, storage]
      system: {name: linux, flavour: debian, version: 13}
    power: {afar: true, stop: {command: sudo poweroff, port: 22}}
    secret_note: token tok_9f8e7d6c5b4a
  plum:
    kind: storage
    box: {make: rack.plum.example.net, ram: '32', capacity: 4000, threads: 0}
    system: {flavour: 192.0.2.30}
    power: {afar: 'false', stop: true}
  fig: {power: {afar: true}}
  10.0.0.12: {kind: compute}
"""
SPEC = {
    "project": "lab", "file": FILE, "nodes": "machines", "versions": [3],
    "fields": {
        "aliases": "other_names", "family": "kind", "roles": ["job", "extra_jobs"], "model": "box.make",
        "cpu": {"model": "box.cpu", "cores": ["box.threads", "box.vcpu"]},
        "memory": {"total": "box.ram", "unit": "GiB"},
        "gpus": {"each": "box.card", "vendor": "maker", "name": "name", "vram": "vram", "unit": "GiB"},
        "disks": {"total": ["box.disks[].size", "box.capacity"], "unit": "GB"},
        "platform": {"os": "system.name", "distro": "system.flavour", "version": "system.version",
                     "arch": "system.arch"},
        "lifecycle": "stage", "zone": "area",
        "target": {"name": "plan.name", "when": "plan.when", "roles": "plan.jobs",
                   "platform": {"os": "plan.system.name", "distro": "plan.system.flavour",
                                "version": "plan.system.version"}}},
    "remote": {"wake": "power.afar", "shutdown": [["power.afar", "power.stop"]]}}
# what the file holds and the document never does, under any key
KEPT_HOME = ("192.0.2", "10.0.0.12", "02:00:5e", "gardener", "QX7RT42", "S3Z9NB0K123456", "/dev/sda", "/srv", "0f8fad5b",
             "poweroff", "tok_9f8e7d6c5b4a", "example.net")


def _git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          timeout=60).stdout.strip()


def _commit(clone: Path, text: str) -> str:
    (clone / FILE).write_text(text, encoding="utf-8")
    _git(clone, "add", "-A")
    _git(clone, "commit", "-q", "-m", "machines")
    return _git(clone, "rev-parse", "HEAD")


@pytest.fixture
def lab(tmp_path, monkeypatch, store):
    """(the root, the read project's clone, configure(providers)): a brain that reads the project lab."""
    root, reg = store.parents[1], tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir(exist_ok=True)
    reg.write_text(f"demo: {{root: {root.as_posix()}}}\nlab: {{title: an orchard, access: read}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    cfg = reg.parent / "config.json"
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))

    def configure(providers, **more):
        data = {"v": 1, "identity": {"owner": "ada"}, "inventory": {"providers": providers}, **more}
        cfg.write_text(json.dumps(data), encoding="utf-8")
        return data
    configure({"orchard": SPEC})
    clone = tmp_path / "lab-clone"
    (clone / "site").mkdir(parents=True)
    _git(clone, "init", "-q", "-b", "main")
    _git(clone, "config", "user.email", "t@example.org")
    _git(clone, "config", "user.name", "t")
    _commit(clone, MACHINES)
    return root, clone, configure


def _pin(lab, pid="orchard", ref="main"):
    return machines.pin(lab[0], pid, lab[1], ref)[:2]


def _of(lab, text: str, **spec):
    """The copy a pin of the file ``text`` writes, the configuration ``SPEC`` with ``spec``."""
    lab[2]({"orchard": {**SPEC, **spec}})
    _commit(lab[1], text)
    copy, errors = _pin(lab)
    assert errors == [], errors
    return copy


def _doc(lab) -> dict:
    return machines.document(config.load(lab[0]).data)


def _node(doc, name) -> dict:
    return next(n for n in doc["nodes"] if n["name"] == name)


# --- what comes out ---------------------------------------------------------------------------------------------------

def test_a_pinned_machine_comes_out_by_the_closed_list_in_the_status_documents_words(lab):
    copy, errors = _pin(lab)
    assert errors == [] and copy["pinned"]["ref"] == _git(lab[1], "rev-parse", "HEAD")
    doc = _doc(lab)
    assert schema.validate("machines", doc, schema.STRICT) == ([], [])
    assert [n["name"] for n in doc["nodes"]] == ["pear", "plum", "fig"]   # the file's order
    assert _node(doc, "pear") == {
        "name": "pear", "provider": "orchard", "aliases": ["old-pear"], "family": "compute",
        "roles": ["worker", "builder"], "model": "Acme Orchard 5",
        "inventory": {"cpu": {"model": "Acme(R) Core 7 CPU @ 2.40GHz", "cores": 16},
                      "memory": {"total_bytes": 32 * 2**30},
                      "gpus": [{"vendor": "acme", "name": "A-900", "vram_bytes": 16 * 2**30}],
                      "platform": {"os": "linux", "distro": "ubuntu", "version": "24.04", "arch": "amd64"}},
        "disks": [{"total_bytes": 10**12}, {"total_bytes": 2 * 10**12}], "lifecycle": "staging", "zone": "home",
        "target": {"name": "pear-2", "when": "2026-12-01", "roles": ["control", "storage"],
                   "platform": {"os": "linux", "distro": "debian", "version": "13", "arch": None}},
        "remote": ["wake", "shutdown"]}
    status = schema.load("status")["properties"]["inventory"]["properties"]   # one name for one fact
    for part in ("cpu", "memory", "platform"):
        assert set(_node(doc, "pear")["inventory"][part]) <= set(status[part]["properties"])
    assert set(_node(doc, "pear")["inventory"]["gpus"][0]) <= set(status["gpus"]["items"]["properties"])


def test_nothing_the_list_does_not_name_comes_out_anywhere(lab, capsys):
    copy, _ = _pin(lab)
    root = str(lab[0])
    assert cli.main(["--root", root, "machines", "--json"]) == 0
    assert cli.main(["--root", root, "machines"]) == 0
    said = capsys.readouterr().out + machines.copy_file("orchard").read_text(encoding="utf-8")
    assert [s for s in KEPT_HOME if s in said] == []
    assert FILE not in said and str(lab[1]) not in said   # nor where it was read
    # counted by field, never shown: a path in a role, a host name as a model, an address as a system and as a name
    assert copy["dropped"] == {"name": 1, "roles": 1, "model": 1, "cpu.cores": 1, "memory": 1, "platform.distro": 1}


def test_a_machine_that_declares_little_says_so_and_never_guesses(lab):
    _pin(lab)
    fig, plum = _node(_doc(lab), "fig"), _node(_doc(lab), "plum")
    assert fig["family"] is fig["model"] is fig["lifecycle"] is fig["zone"] is fig["target"] is None
    assert fig["inventory"]["memory"] == {"total_bytes": None} and fig["inventory"]["gpus"] == fig["disks"] == []
    assert fig["remote"] == ["wake"]          # no proof that it can be shut down
    assert plum["remote"] == []               # « false » written as a text is no yes, whatever else holds
    assert plum["inventory"]["memory"]["total_bytes"] is None   # a size written as a text is not guessed


# --- the closed list --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "192.0.2.17", "host 192.0.2.17 up", "192-0-2-17", "192 0 2 17", "１９２.0.2.17", "10.0.0.0/8", "192.168.1", "172.16",
    "fe80::1", "2001:db8::1", "2001-0db8-85a3", "02:00:5e:10:00:01", "02-00-5e-10-00-01", "0200.5e10.0001",
    "02005e100001", "nas.home", "db.example.net", "rack.local.", "site.yaml", "https://x", "host:8080", "/etc/x",
    "C:\\x", "\\\\nas\\x", "~/x", "ada@nas", "$HOME", "A=b", "port 8080", "PORT-22", "serial QX7RT42", "S/N QX7RT42",
    "SN QX7RT42", "a1b2" * 5, "-".join(["ab12c"] * 5), "0f8fad5b-" + "d9cb-" * 3 + "70867728950e", "7777",
    "enx02005e100001", "nas02005e100001", "02005e-100001", "MAC02-00-5e-10-00-01", "2-0-5e-10-0-1",   # MACs
    "02 - 00 - 5e - 10 - 00 - 01", "host 192. 0. 2. 17", "lan 192 - 0 - 2 - 17", "lan 192.0.2.x",      # and IPv4
    "subnet 10.0.0", "vpn 100.64.0", "net 10/8", "srv/cache", "a/b/c", "open 22/80",
    ".example.net", "-db.example.net", "nas.home-", "nas..home", "nas.école", "nas.рф", "сервер",
    "02ː00ː5eː10ː00ː01", "ᐟetcᐟpasswd", "ǀsrvǀdata", "192ꞏ0ꞏ2ꞏ17",   # letters that look like : / and .
    "password letmein", "password is open", "passphrase (open)", "username ada", "login gardener", "user ada",
    "token abc", "account (ada)", "serial (QX7RT42)", "ports 22 80 443", "port (8080)", "port, 22", "service tag QX7",
    "5551234567", "8080", "x" * 81, "a\u200bb", "٣٣ rack"])
def test_a_text_that_looks_like_what_never_leaves_is_dropped_whatever_its_field(text):
    raw = {"name": "pear", "aliases": [text], "family": text, "roles": [text], "model": text, "lifecycle": text,
           "zone": text, "inventory": {"cpu": {"model": text}, "gpus": [{"vendor": text, "name": text}],
                                       "platform": {"os": text, "distro": text, "arch": text}},
           "target": {"name": text, "when": text, "roles": [text], "platform": {"os": text}}}
    dropped = Counter()
    node = machines.closed(raw, dropped)
    assert node == machines.closed({"name": "pear"}, Counter()) and sum(dropped.values()) == 16
    assert machines.closed({"name": text}, Counter()) is None


@pytest.mark.parametrize("text", [
    "Core i7-8700T", "Intel(R) Xeon(R) W-1270 CPU @ 3.40GHz", "AMD Ryzen 9 5950X 16-Core Processor", "rx7800xt",
    "ProLiant ML30 Gen10 Plus", "ubuntu", "truenas-ce", "k3s-worker", "thermal-compute-candidate", "Mac mini M4",
    "WD SN850X", "token-broker", "secret-store", "x86_64", "Pi 5 Model B Rev 1.0", "Réseau", "login-node-1",
    "user-portal", "port-channel", "Debian GNU/Linux 12 (bookworm)", "AMD Radeon RX 6800/6800 XT / 6900 XT",
    "AMD Ryzen AI 9 HX 370 w/ Radeon 890M", "Intel Xeon E5-2680 v4 @2.40GHz", "Xeon 8C/16T",
    "NVIDIA Corporation GA104 [GeForce RTX 3070] (rev a1)", "facade", "cafe-bar"])
def test_the_words_of_a_machine_pass(text):
    assert machines.closed({"name": "pear", "model": text}, Counter())["model"] == text


@pytest.mark.parametrize("version, out", [(13, "13"), (24.04, "24.04"), ("26.04.1", "26.04.1"), ("10.0.0.1", None),
                                          (True, None), ("6.8.0-45-generic", "6.8.0-45-generic"),
                                          ("10.0.1", "10.0.1")])
def test_a_version_may_be_a_number_and_never_an_address(version, out):
    raw = {"name": "pear", "inventory": {"platform": {"version": version}}}
    assert machines.closed(raw, Counter())["inventory"]["platform"]["version"] == out


@pytest.mark.parametrize("when, out", [(2027, "2027"), ("2026-12", "2026-12"), ("reinstall", "reinstall"), (8080, None),
                                       ("2026-12-01", "2026-12-01"), ("22", None)])
def test_a_plan_may_be_dated(when, out):
    target = machines.closed({"name": "pear", "target": {"when": when, "name": "pear-2"}}, Counter())["target"]
    assert target["when"] == out


def test_a_list_without_end_is_cut_and_counted():
    dropped = Counter()
    node = machines.closed({"name": "pear", "roles": [f"role-{n}" for n in range(1000)]}, dropped)
    assert len(node["roles"]) == machines.MAX_LIST and +dropped == {"roles": 1000 - machines.MAX_LIST}


def test_a_key_added_to_a_copy_by_hand_or_by_another_program_never_comes_out(lab):
    _pin(lab)
    f = machines.copy_file("orchard")
    copy = json.loads(f.read_text(encoding="utf-8"))
    pear = copy["nodes"][0]
    pear["ip"] = pear["inventory"]["address"] = pear["target"]["ip"] = "192.0.2.17"
    pear["model"], pear["remote"] = "host 192.0.2.17", ["wake", "cut", "ssh"]
    copy["dropped"]["192.0.2.17"] = 1
    copy["pinned"]["at"] = "/srv/orchard"
    f.write_text(json.dumps(copy), encoding="utf-8")
    doc = _doc(lab)
    assert "192.0.2" not in json.dumps(doc) and "/srv" not in json.dumps(doc)
    assert schema.validate("machines", doc, schema.STRICT) == ([], [])
    assert _node(doc, "pear")["model"] is None and _node(doc, "pear")["remote"] == ["wake"]


def test_judging_a_machine_twice_changes_nothing(lab):
    copy, _ = _pin(lab)
    for node in copy["nodes"]:
        again = Counter()
        assert machines.closed(node, again) == node and not +again


def test_a_name_means_one_machine(lab):
    """Two machines joined by one alias would be drawn as one box: an ambiguous alias is left out."""
    lab[2]({"orchard": {**SPEC, "nodes": "list", "key": "id", "versions": []}})
    _commit(lab[1], "list:\n- {id: pear, other_names: [Plum, shared, old]}\n- {id: plum, other_names: [shared]}\n"
                    "- {id: PEAR}\n- {kind: compute}\n")
    copy, errors = _pin(lab)
    assert errors == [] and [(n["name"], n["aliases"]) for n in copy["nodes"]] == [("pear", ["old"]), ("plum", [])]
    assert copy["dropped"] == {"name": 2, "aliases": 3}   # PEAR twice, and one without a name


def test_no_entry_of_the_file_disappears_in_silence(lab):
    copy = _of(lab, "version: 3\nmachines: {pear: , plum: {kind: compute}, fig: [a], kiwi: compute}\n")
    assert [n["name"] for n in copy["nodes"]] == ["pear", "plum"]   # nothing under its name: it declares nothing
    assert copy["dropped"] == {"name": 2}
    assert _of(lab, "version: 3\nmachines: {}\n")["nodes"] == []     # the last machine is gone: that is said too
    row = _doc(lab)["providers"][0]
    assert row["state"] == "pinned" and row["machines"] == 0


def test_a_version_keeps_the_zero_its_file_writes(lab):
    copy = _of(lab, "version: 3\nmachines: {pear: {system: {version: 24.10}, box: {capacity: 1.5}}}\n")
    assert copy["nodes"][0]["inventory"]["platform"]["version"] == "24.10"
    assert copy["nodes"][0]["disks"] == [{"total_bytes": 1_500_000_000}]


def test_a_size_past_any_machine_is_dropped_and_never_a_crash(lab):
    copy = _of(lab, f"version: 3\nmachines: {{pear: {{box: {{capacity: {'9' * 400}, ram: 1.5e+308}}}}}}\n")
    assert copy["nodes"][0]["disks"] == [] and copy["dropped"] == {"memory": 1, "disks": 1}


def test_cards_and_disks_are_read_however_the_file_groups_them(lab):
    copy = _of(lab, "version: 3\nmachines:\n"
                    "  pear: {box: {card: [{name: A-900, vram: 8}, {name: A-901}], disks: {size: 500}}}\n"
                    "  plum: {box: {card: A-900}}\n  fig: {box: {card: [7]}}\n")
    pear, plum, fig = copy["nodes"]
    assert [(g["name"], g["vram_bytes"]) for g in pear["inventory"]["gpus"]] == [("A-900", 8 * 2**30), ("A-901", None)]
    assert pear["disks"] == [{"total_bytes": 500 * 10**9}]   # one disk written alone, without its list
    assert plum["inventory"]["gpus"] == [{"vendor": None, "name": "A-900", "vram_bytes": None}]
    assert fig["inventory"]["gpus"] == [] and copy["dropped"] == {"gpus.name": 1}


@pytest.mark.parametrize("value, yes", [
    (True, True), (1, True), ("yes", True), ("Enabled", True), ({"command": "x"}, True), ([True], True),
    ({"enabled": True}, True), (False, False), (0, False), (None, False), ("disabled", False), ("d", False),
    ("never", False), ("unknown", False), ("n/a", False), ({}, False), ([], False), ([False], False),
    ({"enabled": False, "command": "x"}, False)])
def test_only_a_yes_proves_that_a_machine_can_be_woken(value, yes):
    assert machines._extract("pear", {"power": {"afar": value}}, SPEC)["remote"] == (["wake"] if yes else [])


def test_the_age_is_the_commits_and_not_the_pins(lab, capsys, monkeypatch):
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2020-01-01T12:00:00+02:00")
    _of(lab, "version: 3\nmachines: {pear: {kind: compute}}\n")
    pinned = _doc(lab)["providers"][0]["pinned"]
    assert pinned["committed"] == "2020-01-01T10:00:00Z" and pinned["at"] > "2026"
    assert cli.main(["--root", str(lab[0]), "machines"]) == 0
    assert "(written 2020-01-01, read 20" in capsys.readouterr().out


def test_a_field_no_machine_declares_is_said_at_the_pin(lab, capsys):
    lab[2]({"orchard": {**SPEC, "fields": {"family": "sort", "roles": ["job", "nowhere"], "model": "box.make"},
                        "remote": {"wake": "power.far"}}})
    assert cli.main(["--root", str(lab[0]), "machines", "pin", "orchard", "--from", str(lab[1]), "--ref", "main"]) == 0
    out = capsys.readouterr().out
    assert "mapped to fields.family, remote.wake: a path mistyped" in out and "roles" not in out.split("left out")[0]


def test_the_text_view_says_every_fact_it_has(lab, capsys):
    _pin(lab)
    assert cli.main(["--root", str(lab[0]), "machines"]) == 0
    pear = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("  pear"))
    for fact in ("(old-pear)", "compute, worker + builder, zone home", "Acme Orchard 5", "16 cores", "32 GiB of memory",
                 "A-900 (16 GiB)", "2 disk(s), 3 TB", "ubuntu 24.04 amd64", "staging",
                 "planned: pear-2, debian 13 (2026-12-01)", "remote: wake and shutdown"):
        assert fact in pear, fact


def test_the_schema_is_closed_so_that_a_new_field_is_a_change_of_the_contract():
    s, open_ = schema.load("machines"), []

    def walk(node, at):
        if isinstance(node, dict):
            if "properties" in node and node.get("additionalProperties") is not False:
                open_.append(at)
            for k, v in node.items():
                walk(v, f"{at}.{k}")
    walk(s, "machines")
    assert open_ == []
    assert set(s["$defs"]["node"]["required"]) == set(s["$defs"]["node"]["properties"])
    entry = contracts.by_id()["machines"]
    assert entry.version() == schema.known_v("machines") == machines.V and entry.schema == "schemas/machines.schema.json"


# --- the pin ----------------------------------------------------------------------------------------------------------

def test_a_pin_reads_the_commit_and_never_touches_the_clone(lab):
    first = _git(lab[1], "rev-parse", "HEAD")
    _commit(lab[1], MACHINES.replace("Acme Orchard 5", "Acme Orchard 6"))
    (lab[1] / FILE).write_text("machines: {}\n", encoding="utf-8")   # a later edit, not committed
    copy, _ = _pin(lab, ref=first)
    assert copy["pinned"]["ref"] == first and copy["nodes"][0]["model"] == "Acme Orchard 5"
    assert _git(lab[1], "status", "--porcelain") == f"M {FILE}"
    assert _pin(lab)[0]["nodes"][0]["model"] == "Acme Orchard 6"


@pytest.mark.parametrize("text, why", [
    ("version: 4\nmachines: {pear: {}}\n", "is not one this provider reads (3)"),
    ("version: 3\nnodes: {pear: {}}\n", "no mapping nor list of machines at 'machines'"),
    ("version: 3\nmachines: {192.0.2.1: {}}\n", "none of its 1 entries is a machine with a name that may be shown"),
    ("version: !!int 192.0.2.1\n", "not a YAML document (ValueError)"),
    ("version: !!bool 192.0.2.1\n", "not a YAML document (KeyError)"),
    ("version: !192.0.2.1 x\n", "not a YAML document (ConstructorError)"),
    ("version: !!timestamp x\n", "not a YAML document (AttributeError)"),
    ("- [", "not a YAML document"), ("just 192.0.2.1\n", "is not one this provider reads")])
def test_a_file_it_does_not_read_is_refused_and_the_copy_kept(lab, capsys, text, why):
    kept = json.dumps(_pin(lab)[0])
    _commit(lab[1], text)
    assert cli.main(["--root", str(lab[0]), "machines", "pin", "orchard", "--from", str(lab[1]), "--ref", "main"]) == 1
    err = capsys.readouterr().err
    assert why in err and "192.0.2.1" not in err   # no refusal quotes the file
    assert json.dumps(json.loads(machines.copy_file("orchard").read_text(encoding="utf-8"))) == kept


def test_a_pin_is_refused_before_git_runs(lab):
    assert "not a provider" in _pin(lab, pid="cellar")[1][0]
    assert "a commit or a tag" in _pin(lab, ref="--output=x")[1][0]
    assert "not a commit of this clone" in _pin(lab, ref="nowhere")[1][0]
    lab[2]({"orchard": {**SPEC, "project": "demo"}})   # a project the brain writes is not read through a pin
    assert "not an access: read project" in _pin(lab)[1][0]
    assert not machines.copy_file("orchard").exists()


# --- the configuration ------------------------------------------------------------------------------------------------

def _fields(**kw) -> dict:
    return {**SPEC, "fields": {**SPEC["fields"], **kw}}


@pytest.mark.parametrize("spec, why", [
    (_fields(model="box.serial"), "fields.model: 'box.serial' names what never leaves"),
    (_fields(zone=["area", "net.macAddress"]), "'net.macAddress' names what never leaves"),
    (_fields(roles="power.user_env"), "names what never leaves"),
    (_fields(gpus={"each": "box.card", "name": "uuid"}), "fields.gpus.name: 'uuid' names what never leaves"),
    ({**SPEC, "key": "ip"}, "key: 'ip' names what never leaves"),
    (_fields(memory={"total": "box.ram"}), "fields.memory: total needs its unit"),
    (_fields(memory="box.ram"), "expected object, got str"),
    (_fields(memory={"total": "box.ram", "unit": ["GiB"]}), "memory"),
    (_fields(gpus={"name": "box.card"}), "fields.gpus: each, the path of the card"),
    ({**SPEC, "file": "/"}, "a path in the project's repository is expected"),
    ({"project": "lab", "fields": {}}, "missing 'file'"), ("lab", "expected object")])
def test_a_mapping_that_would_read_the_wrong_thing_is_refused_everywhere(lab, spec, why):
    data = lab[2]({"orchard": spec})
    assert why in _pin(lab)[1][0]
    row = _doc(lab)["providers"][0]
    assert row["state"] == "unreadable" and why in row["reason"]
    assert any(why in e for e in config.check_config(config.load(lab[0]))), data


@pytest.mark.parametrize("path, refused", [
    *((p, True) for p in ("hardware.serialnumber", "box.service_tag", "box.assetTag", "net.MACAddress", "net.IPAddress",
                          "net.macaddr", "net.hwaddr", "net.fqdn", "apikey", "pwd", "psk", "credentials", "serials",
                          "tokens", "users", "net.ips[]", "passwords", "box.product_key")),
    *((p, False) for p in ("hardware.model", "description", "shipping.state", "maker", "tasks", "host", "hostname",
                           "hardware.ram_gb", "monkey", "support", "pins_count_total"))])
def test_a_path_is_refused_by_what_its_name_says(path, refused):
    assert bool(machines.problems("orchard", _fields(model=path))) == (refused or path == "pins_count_total")


def test_a_provider_id_that_is_no_file_name_reads_nothing(lab):
    lab[2]({"../orchard": SPEC})
    assert "names its pinned copy" in _pin(lab, pid="../orchard")[1][0]
    assert _doc(lab)["providers"][0]["state"] == "unreadable"


def test_the_configuration_of_the_fixture_passes_the_check(lab):
    assert [e for e in config.check_config(config.load(lab[0])) if "inventory" in e] == []


# --- reading the copy -------------------------------------------------------------------------------------------------

def test_no_machine_is_never_silence(lab, capsys):
    row = _doc(lab)["providers"][0]
    assert row["state"] == "unpinned" and "brain machines pin orchard" in row["reason"] and row["pinned"] is None
    assert cli.main(["--root", str(lab[0]), "machines"]) == 0 and "orchard: unpinned" in capsys.readouterr().out
    _pin(lab)
    f = machines.copy_file("orchard")
    good = json.loads(f.read_text(encoding="utf-8"))
    for bad, why in (("{", "not readable"), ("[]", "its v is not one"),
                     (json.dumps({**good, "v": 2}), "its v is not one"),
                     (json.dumps({**good, "pinned": {}}), "not a pinned copy"),
                     (json.dumps({**good, "nodes": [None]}), "not a pinned copy"),
                     (json.dumps({**good, "nodes": [{"family": "compute"}]}), "not a pinned copy"),
                     (json.dumps({**good, "project": "cellar"}), "another project")):
        f.write_text(bad, encoding="utf-8")
        doc = _doc(lab)
        row = doc["providers"][0]
        assert row["state"] == "unreadable" and why in row["reason"] and doc["nodes"] == []
        assert str(paths.brain_home()) not in row["reason"]
        assert schema.validate("machines", doc, schema.STRICT) == ([], [])


def test_the_command_from_the_pin_to_a_cut_write(lab, capsys, monkeypatch):
    """The command line end to end: pin, read, a write that stops half way, a copy that cannot be read."""
    root = ["--root", str(lab[0])]
    pin = [*root, "machines", "pin", "orchard", "--from", str(lab[1]), "--ref", "main"]
    assert cli.main(pin) == 0
    said = capsys.readouterr().out
    assert "3 machine(s), 6 value(s) left out (name 1, roles 1, model 1," in said and "192.0.2" not in said
    assert cli.main([*root, "machines", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert len(doc["nodes"]) == 3 and doc["providers"][0]["dropped"]["model"] == 1   # left out is not absent: it is said
    assert cli.main([*root, "machines"]) == 0 and "left out: name 1, roles 1, model 1," in capsys.readouterr().out
    f = machines.copy_file("orchard")
    kept = f.read_bytes()
    monkeypatch.setenv("BRAIN_FAULT", "write:disk-full")
    assert cli.main(pin) == 1
    assert "orchard.json: not written (OSError" in capsys.readouterr().err
    assert f.read_bytes() == kept and [x.name for x in f.parent.iterdir()] == ["orchard.json"]
    monkeypatch.delenv("BRAIN_FAULT")
    f.write_bytes(kept[:len(kept) // 2])
    assert cli.main([*root, "machines", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["nodes"] == [] and doc["providers"][0]["state"] == "unreadable"
    assert cli.main([*root, "machines"]) == 0 and "orchard: unreadable" in capsys.readouterr().out


def test_two_providers_are_never_joined_here(lab):
    """The same names in two projects stay two machines, each with its provider: the join is the reader's."""
    lab[2]({"orchard": SPEC, "cellar": SPEC})
    assert _pin(lab)[1] == _pin(lab, pid="cellar")[1] == []
    assert [(n["provider"], n["name"]) for n in _doc(lab)["nodes"]] == [
        (p, n) for p in ("orchard", "cellar") for n in ("pear", "plum", "fig")]


def test_without_a_provider_the_document_is_empty_and_valid(lab, capsys):
    lab[2]({})
    assert cli.main(["--root", str(lab[0]), "machines", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc == {"v": 1, "format": "machines/v1", "providers": [], "nodes": []}
    assert machines.lines(doc)[0].startswith("no provider")


@pytest.mark.parametrize("text, why", [("{", "config.json"), ('{"v": 1, "inventory": {"providers": ["lab"]}}',
                                                              "a mapping of providers by id is expected")])
def test_a_configuration_that_cannot_be_read_is_not_one_without_providers(lab, capsys, text, why):
    Path(config.config_file(lab[0])).write_text(text, encoding="utf-8")
    assert cli.main(["--root", str(lab[0]), "machines", "--json"]) == 1
    said = capsys.readouterr()
    assert said.out == "" and why in said.err
    assert why in _pin(lab)[1][0]
    assert "does not say its inventory providers" in tiers._inventory(lab[0], "box1")["note"]


@pytest.mark.parametrize("name", ["older", "newer"])
def test_the_fixtures_are_read_by_the_schema(name):
    doc = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    errors, unknown = schema.validate("machines", doc, schema.READ)
    assert errors == [] and bool(unknown) == (name == "newer")   # a later key is a note, never an error


# --- brain doctor -----------------------------------------------------------------------------------------------------

def test_doctor_names_the_machines_and_counts_this_one_once(lab, monkeypatch):
    lab[2]({"orchard": SPEC}, hosts={"box1": {"aliases": ["Old-Pear"]}})
    _pin(lab)
    block = tiers._inventory(lab[0], "box1")
    assert block["providers"] == ["local", "orchard"] and block["nodes"] == ["box1", "plum", "fig"]   # pear is box1
    assert "orchard: 3 machine(s) declared, pinned at" in block["note"]
    machines.copy_file("orchard").unlink()
    block = tiers._inventory(lab[0], "box1")
    assert block["providers"] == ["local"] and block["nodes"] == ["box1"] and "orchard: unpinned" in block["note"]
    lab[2]({})
    assert tiers._inventory(lab[0], "box1")["note"].startswith("this machine alone: no inventory provider is declared")
    monkeypatch.setattr(machines, "document", lambda cfg: 1 / 0)
    assert "could not be read (ZeroDivisionError" in tiers._inventory(lab[0], "box1")["note"]


# --- the third review: the numbers, the empties and the shapes of real files ------------------------------------------

@pytest.mark.parametrize("accepted, written, read", [
    ("3.1", "3.10", False), ("3.10", "3.10", True), ("3.10", "3.1", False), ("3.1", "3.1", True), ("3", "3", True),
    ("3", "'3'", True), (3, "3", True)])
def test_the_version_gate_compares_what_the_file_writes(lab, accepted, written, read):
    lab[2]({"orchard": {**SPEC, "versions": [accepted]}})
    _commit(lab[1], f"version: {written}\nmachines: {{pear: {{kind: compute}}}}\n")
    copy, errors = _pin(lab)
    assert (copy is not None) == read, errors


def test_the_version_and_the_list_are_found_where_the_mapping_says_or_at_their_usual_names(lab):
    text = "meta: {format: 7}\nnodes: [{name: pear, kind: compute}]\n"
    spec = {k: v for k, v in SPEC.items() if k not in ("nodes", "versions")}
    lab[2]({"orchard": {**spec, "version_path": "meta.format", "versions": ["7"]}})
    _commit(lab[1], text)
    assert [n["name"] for n in _pin(lab)[0]["nodes"]] == ["pear"]
    lab[2]({"orchard": {**spec, "version_path": "meta.format", "versions": ["8"]}})
    assert "its meta.format is not one" in _pin(lab)[1][0]


def test_a_number_and_a_key_are_what_the_file_writes(lab):
    copy = _of(lab, "version: 3\nmachines:\n  no: {system: {version: 010}}\n  null: {}\n  24.10: {}\n  ~: {}\n"
                    "  on: &a {kind: compute}\n  off: {<<: *a, job: worker}\n  plum: {system: {version: 24:04}}\n")
    assert [n["name"] for n in copy["nodes"]] == ["no", "null", "on", "off", "plum"]
    assert copy["nodes"][0]["inventory"]["platform"]["version"] == "010"
    assert copy["nodes"][3]["family"] == "compute" and copy["nodes"][3]["roles"] == ["worker"]   # a merge still merges
    assert copy["dropped"] == {"name": 2, "platform.version": 1}   # 24.10 and ~ name no machine; 24:04 is no version


@pytest.mark.parametrize("empty", ["''", "' '", "[]", "{}", "~"])
def test_a_field_left_empty_gives_way_to_the_next_path(lab, empty):
    fields = {**SPEC["fields"], "family": ["kind", "sort"], "model": ["box.make", "box.product"],
              "cpu": {"cores": ["box.threads", "box.vcpu"]}, "memory": {"total": ["box.ram", "box.mem"], "unit": "GiB"}}
    copy = _of(lab, f"version: 3\nmachines: {{pear: {{kind: {empty}, sort: compute, box: {{make: {empty}, product: Acme 5, "
                    f"threads: {empty}, vcpu: 8, ram: {empty}, mem: 32}}}}}}\n", fields=fields)
    pear = copy["nodes"][0]
    assert (pear["family"], pear["model"], pear["inventory"]["cpu"]["cores"]) == ("compute", "Acme 5", 8)
    assert pear["inventory"]["memory"]["total_bytes"] == 32 * 2**30 and copy["dropped"] == {}


def test_a_name_left_blank_counts(lab):
    copy = _of(lab, 'version: 3\nmachines: [{name: pear}, {name: " "}, {name: "\\u00a0"}, {name: ""}, {name: ~}]\n')
    assert [n["name"] for n in copy["nodes"]] == ["pear"] and copy["dropped"] == {"name": 4}


def test_a_card_or_a_disk_the_mapping_cannot_read_is_counted_never_one_less(lab):
    copy = _of(lab, "version: 3\nmachines:\n"
                    "  pear: {box: {disks: [{size: 500}, 2000, '4 TB', {model: x}], card: {gpu0: {name: A-900}}}}\n"
                    "  plum: {box: {disks: {sda: {size: 500}, sdb: {size: 500}}, card: [{maker: acme}, {}, '']}}\n")
    pear, plum = copy["nodes"]
    assert pear["disks"] == [{"total_bytes": 500 * 10**9}] and pear["inventory"]["gpus"] == []
    assert plum["disks"] == [] and plum["inventory"]["gpus"] == [{"vendor": "acme", "name": None, "vram_bytes": None}]
    assert copy["dropped"] == {"gpus.name": 1, "disks": 4}


def test_the_cards_come_from_the_first_path_that_gives_any(lab):
    fields = {**SPEC["fields"], "gpus": {"each": ["box.none", "box.cards", "box.card"], "name": "name"}}
    copy = _of(lab, "version: 3\nmachines: {pear: {box: {cards: [{name: A-900}], card: {name: A-900}}}}\n", fields=fields)
    assert [g["name"] for g in copy["nodes"][0]["inventory"]["gpus"]] == ["A-900"]


@pytest.mark.parametrize("unit, size", [("B", 1), ("MB", 10**6), ("MiB", 2**20), ("GB", 10**9), ("GiB", 2**30),
                                        ("TB", 10**12), ("TiB", 2**40)])
def test_a_size_is_read_in_the_unit_of_its_file(unit, size):
    spec = _fields(memory={"total": "box.ram", "unit": unit})
    assert machines._extract("pear", {"box": {"ram": 3}}, spec)["inventory"]["memory"]["total_bytes"] == 3 * size


def test_more_cores_than_any_machine_has_is_a_mistake_and_counts():
    dropped = Counter()
    node = machines.closed({"name": "pear", "inventory": {"cpu": {"cores": 5000}}}, dropped)
    assert node["inventory"]["cpu"]["cores"] is None and +dropped == {"cpu.cores": 1}


@pytest.mark.parametrize("value", [{"mac": None}, {"mac": "", "iface": " "}, [{"mac": None}], {"wake": False},
                                   {"supported": False, "how": []}])
def test_a_mapping_left_empty_proves_nothing(value):
    assert machines._extract("pear", {"power": {"afar": value}}, SPEC)["remote"] == []


def test_the_note_names_no_field_that_is_declared(lab):
    lab[2]({"orchard": SPEC})
    _commit(lab[1], "version: 3\nmachines: {pear: {power: {afar: false, stop: disabled}, box: {card: A-900}}}\n")
    note = machines.pin(lab[0], "orchard", lab[1], "main")[2][0]
    assert "remote" not in note and "gpus.name" not in note and "gpus.vram" in note and "fields.family" in note


def test_a_key_written_twice_is_said_and_never_quoted(lab, capsys):
    _commit(lab[1], "version: 3\nmachines: {pear: {}, plum: {}}\nmachines: {fig: {kind: a}, fig: {kind: b}}\n")
    assert cli.main(["--root", str(lab[0]), "machines", "pin", "orchard", "--from", str(lab[1]), "--ref", "main"]) == 0
    out = capsys.readouterr().out
    assert "writes 2 key(s) twice in one mapping" in out and "fig" not in out


@pytest.mark.parametrize("text", [
    f"version: 3\nx: 1{':00' * 200}.5\nmachines: {{pear: {{}}}}\n", f"version: 0x{'f' * 4000}\nmachines: {{pear: {{}}}}\n",
    f"version: 3\nmachines: {{pear: {{power: {{afar: {'[' * 700}1{']' * 700}}}}}}}\n"])
def test_a_file_no_reader_can_hold_is_refused_not_a_crash(lab, capsys, text):
    _commit(lab[1], text)
    assert cli.main(["--root", str(lab[0]), "machines", "pin", "orchard", "--from", str(lab[1]), "--ref", "main"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ") and len(err) < 400


def test_a_signed_commit_keeps_its_age_whatever_git_is_told_to_show(lab, monkeypatch):
    """log.showSignature writes a line before the date a format asks for."""
    asked = []
    real = machines.atlaspin._git

    def git(checkout, *args):
        asked.append(args)
        return real(checkout, *args)
    monkeypatch.setattr(machines.atlaspin, "_git", git)
    _git(lab[1], "config", "log.showSignature", "true")
    _pin(lab)
    assert _doc(lab)["providers"][0]["pinned"]["committed"]
    assert any("--no-show-signature" in a for a in asked if a[0] == "show" and "--format=%ct" in a)


@pytest.mark.parametrize("part, value", [
    ("ref", int("1" * 40)), ("dropped", [1]), ("inventory", "x"), ("disks", 5), ("aliases", "old"), ("remote", {}),
    ("target", "later"), ("name", ["pear"])])
def test_a_copy_of_another_shape_is_unreadable_not_empty(lab, part, value):
    _pin(lab)
    f = machines.copy_file("orchard")
    copy = json.loads(f.read_text(encoding="utf-8"))
    where = copy["pinned"] if part == "ref" else copy if part == "dropped" else copy["nodes"][0]
    where[part] = value
    f.write_text(json.dumps(copy), encoding="utf-8")
    doc = _doc(lab)
    assert doc["providers"][0]["state"] == "unreadable" and doc["nodes"] == [] and machines.lines(doc)


@pytest.mark.parametrize("project", ["https://git.example.net/lab", "/srv/lab", "ada@lab"])
def test_a_project_that_is_no_name_is_refused_and_never_shown(lab, project):
    lab[2]({"orchard": {**SPEC, "project": project}})
    errors = [e for e in config.check_config(config.load(lab[0])) if "inventory" in e]
    assert errors and project not in " ".join(errors + _pin(lab)[1]) + json.dumps(_doc(lab))
    assert _doc(lab)["providers"][0]["project"] == ""


def test_a_project_whose_name_makes_no_file_name_is_pinned_all_the_same(lab):
    """The copy is named after the provider: only brain graphs pin names one after the project."""
    reg = Path(projects.registry_file(lab[0]))
    reg.write_text(reg.read_text(encoding="utf-8") + "Lab.2: {title: another orchard, access: read}\n", encoding="utf-8")
    lab[2]({"orchard": {**SPEC, "project": "Lab.2"}})
    assert _pin(lab)[1] == []


def test_local_is_this_machines_own_provider(lab):
    lab[2]({"local": SPEC})
    assert "not local" in _pin(lab, pid="local")[1][0]


def test_doctor_counts_this_machine_once_by_its_own_name_too(lab):
    _pin(lab)
    assert tiers._inventory(lab[0], "PEAR")["nodes"] == ["PEAR", "plum", "fig"]


# --- the last pass: what a careless file writes in two forms ----------------------------------------------------------

def test_a_part_written_as_a_text_or_a_list_is_counted_never_nothing(lab):
    """system: ubuntu 24.04 where the mapping reads system.distro: something is declared, and it is not read."""
    copy = _of(lab, "version: 3\nmachines:\n"
                    "  pear: {system: {flavour: ubuntu}, plan: {name: pear-2}, box: {make: Acme 5, ram: 32}}\n"
                    "  plum: {system: ubuntu 24.04, plan: pear-3, box: Acme 5}\n"
                    "  fig: {box: [{make: Acme 5, ram: 32}], plan: none, system: false, power: on}\n",
               fields={k: SPEC["fields"][k] for k in ("model", "platform", "target", "disks")})
    pear, plum, fig = copy["nodes"]
    assert pear["model"] == "Acme 5" and plum["model"] is fig["model"] is None and fig["remote"] == []
    assert copy["dropped"] == {"model": 2, "platform.os": 1, "platform.distro": 1, "platform.version": 1,
                               "platform.arch": 1, "disks": 2, "target.name": 1, "target.when": 1, "target.roles": 1,
                               "target.platform.os": 1, "target.platform.distro": 1, "target.platform.version": 1}


def test_a_later_path_wins_over_one_that_cannot_be_read(lab):
    fields = {"model": ["box.make", "chassis"], "roles": ["jobs[].name", "job"]}
    copy = _of(lab, "version: 3\nmachines: {pear: {box: Acme, chassis: Acme 5, jobs: [{name: worker}, builder]}}\n",
               fields=fields)
    assert copy["nodes"][0]["model"] == "Acme 5" and copy["nodes"][0]["roles"] == ["worker"]
    assert copy["dropped"] == {"roles": 1}


@pytest.mark.parametrize("said", ["none", "no", "false", "~", "[]", "{}", "''", "n/a", "[none]", "'-'"])
def test_a_card_or_a_disk_said_to_be_absent_is_none_and_counts_nothing(lab, said):
    copy = _of(lab, f"version: 3\nmachines: {{pear: {{box: {{card: {said}, disks: {said}, capacity: {said}}}}}}}\n")
    assert copy["nodes"][0]["inventory"]["gpus"] == copy["nodes"][0]["disks"] == [] and copy["dropped"] == {}


def test_two_merges_in_one_mapping_both_merge_the_later_first(lab):
    copy = _of(lab, "version: 3\nsite: &site {area: home, stage: live, kind: a}\nworker: &worker {kind: compute}\n"
                    "more: &more {job: worker, area: attic}\nmachines:\n"
                    "  pear:\n    <<: *site\n    <<: *worker\n    stage: staging\n"
                    "  plum:\n    <<: [*site, *worker]\n    <<: *more\n")
    pear, plum = copy["nodes"]
    assert (pear["zone"], pear["family"], pear["lifecycle"]) == ("home", "compute", "staging")
    assert (plum["zone"], plum["family"], plum["roles"]) == ("attic", "a", ["worker"])


# names of more than one letter: PyYAML 6.0.4 tells two keys apart by the identity of their text, and Python keeps one
# object for a letter
@pytest.mark.parametrize("said, kind", [
    ("{<<: *site}", "site"),
    ("{<<: [*site, *work]}", "site"),                        # the first of a list wins, as YAML says
    ("{<<: [*work, *site]}", "work"),
    ("{<<: [*site, *work], kind: own}", "own"),
    ("{kind: own, <<: [*site, *work]}", "own"),
    ("{<<: *site, <<: *work}", "work"),                      # the later of two
    ("{<<: *work, <<: [*site, *work]}", "site"),
    ("{<<: [{<<: [*work, *site]}, *site]}", "work"),         # a merge in a merged one
    ("&self {<<: [*self, *site], area: home}", "site"),      # itself
])
def test_a_merge_reads_the_same_whatever_the_yaml_library_does_of_it(said, kind):
    text = f"site: &site {{kind: site, area: home}}\nwork: &work {{kind: work, area: home}}\npear: {said}\n"
    assert graph.load_yaml_written(text)["pear"] == {"kind": kind, "area": "home"}


@pytest.mark.parametrize("said", ["{<<: 3}", "{<<: [*site, 3]}", "{<<: 3, <<: *site}", "{<<: [[*site]]}"])
def test_a_merge_of_what_is_no_mapping_is_refused(said):
    with pytest.raises(graph.unreadable()):
        graph.load_yaml_written(f"site: &site {{kind: site}}\npear: {said}\n")


@pytest.mark.parametrize("said", ["''", "n/a", "no", "none", "'-'", "{}", "~", "[]", "unknown", "0"])
def test_a_disk_that_says_no_size_is_counted_and_is_not_one_said_to_be_absent(lab, said):
    disks = f"[{{size: 500}}, {{model: A-1, size: {said}}}]"
    copy = _of(lab, f"version: 3\nmachines: {{pear: {{box: {{disks: {disks}}}}}}}\n")
    assert copy["nodes"][0]["disks"] == [{"total_bytes": 500 * 10**9}] and copy["dropped"] == {"disks": 1}


@pytest.mark.parametrize("disks, paths_, read, lost", [
    ("[{size: 500}, {capacity: 1000}]", ["disks[].size", "disks[].capacity"], [500, 1000], 0),
    ("[{size: 500}, 2000]", ["disks[].size", "disks[]"], [500, 2000], 0),
    ("[{size: 500, capacity: 500}]", ["disks[].size", "disks[].capacity"], [500], 0),     # one disk, two names
    ("[{size: big, capacity: 500}, {model: x}]", ["disks[].size", "disks[].capacity"], [500], 2),
    ("[&ssd {size: 500}, *ssd, *ssd]", ["disks[].size", "disks[].capacity"], [500, 500, 500], 0),
    ("[&bad {model: x}, *bad]", ["disks[].size", "disks[].capacity"], [], 2),
    ("{front: &two [{size: 1}, {size: 2}], rear: *two}", ["disks.front[].size", "disks.rear[].size"], [1, 2, 1, 2], 0),
    ("{one: &size 500, two: *size}", ["disks.one", "disks.two"], [500, 500], 0),
    ("[{ssd: 500, hdd: 4000}]", ["disks[].ssd", "disks[].hdd"], [500], 1),                # another size is counted
    ("[{ssd: 500, hdd: 4 TB}]", ["disks[].ssd", "disks[].hdd"], [500], 1),
    ("[{hdd: 4000, ssd: 512 GB}]", ["disks[].ssd", "disks[].hdd"], [4000], 1),              # in either order
    ("[{ssd: [500 GB, 500 GB], hdd: 4000}]", ["disks[].ssd", "disks[].hdd"], [4000], 2),
    ("[{boot: {size: 500}, data: 2 x 4 TB}]", ["disks[].boot.size", "disks[].data.size"], [500], 1),
    ("[{boot: 500, data: {size: 4000}}]", ["disks[].boot", "disks[].data"], [500], 1),
    ("[{boot: 2 x 4 TB}]", ["disks[].boot.size", "disks[].boot.capacity"], [], 1),
    ("[{size: 1000204886016, capacity: 1000}]", ["disks[].size", "disks[].capacity"], [1000], 1),
    ("2 x 500 GB", ["disks[].size", "disks.total"], [], 1),                               # one text, met by two paths
    ("[true, true]", ["disks[].bays[].size"], [], 2),
    ("['?', '?']", ["disks[].bays[].size"], [], 2),
])
def test_a_disk_is_read_once_by_any_of_its_names_and_counted_once(lab, disks, paths_, read, lost):
    fields = {**SPEC["fields"], "disks": {"total": [f"box.{p}" for p in paths_], "unit": "GB"}}
    copy = _of(lab, f"version: 3\nmachines: {{pear: {{box: {{disks: {disks}}}}}}}\n", fields=fields)
    assert [d["total_bytes"] // 10**9 for d in copy["nodes"][0]["disks"]] == read
    assert copy["dropped"] == ({"disks": lost} if lost else {})


def test_a_number_given_several_times_is_no_machines_total(lab):
    """Two processors of 28, four modules of 32: neither 28 nor 32 is the machine's, and nothing is added up."""
    fields = {"cpu": {"model": "cpus[].model", "cores": ["cpus[].threads", "threads"]},
              "memory": {"total": "dimms[].size", "unit": "GiB"}, "gpus": {"each": "card", "name": "name",
                                                                            "vram": "banks[].size", "unit": "GiB"}}
    two = "cpus: [{model: A 1, threads: 28}, {model: A 1, threads: 28}], dimms: [{size: 32}, {size: 32}]"
    card = "card: {name: A-900, banks: [{size: 8}, {size: 8}]}"
    copy = _of(lab, f"version: 3\nmachines:\n  pear: {{{two}, {card}}}\n"
                    f"  plum: {{{two}, threads: 56}}\n"
                    "  fig: {cpus: [{model: A 1, threads: 28}], dimms: [{size: none}, {size: 32}, {size: 0}]}\n",
               fields=fields)
    pear, plum, fig = [n["inventory"] for n in copy["nodes"]]
    assert pear["cpu"] == {"model": "A 1", "cores": None} and pear["memory"]["total_bytes"] is None
    assert pear["gpus"] == [{"vendor": None, "name": "A-900", "vram_bytes": None}]
    assert plum["cpu"]["cores"] == 56 and fig["cpu"]["cores"] == 28 and fig["memory"]["total_bytes"] == 32 * 2**30
    assert copy["dropped"] == {"cpu.cores": 1, "memory": 2, "gpus.vram": 1}


def test_a_card_said_to_be_absent_by_its_name_is_none(lab):
    copy = _of(lab, "version: 3\nmachines:\n  pear: {box: {card: {maker: none, name: none, vram: 0}}}\n"
                    "  plum: {box: {card: {name: n/a}}}\n  fig: {box: {card: {maker: none, name: A-900, vram: 8}}}\n"
                    "  lime: {box: {card: {maker: acme, name: none}}}\n")
    cards = [n["inventory"]["gpus"] for n in copy["nodes"]]
    assert cards == [[], [], [{"vendor": None, "name": "A-900", "vram_bytes": 8 * 2**30}],
                     [{"vendor": "acme", "name": None, "vram_bytes": None}]] and copy["dropped"] == {}


def test_a_name_said_to_be_absent_gives_way_to_the_next_and_hides_no_other_card(lab):
    fields = {"gpus": {"each": ["igpu", "gpu"], "vendor": ["maker", "brand"], "name": ["label", "model"],
                       "vram": "vram", "unit": "GiB"}}
    copy = _of(lab, "version: 3\nmachines:\n"
                    "  pear: {gpu: [{label: n/a, model: A-900}, {label: '-', maker: n/a, brand: acme, vram: 8}]}\n"
                    "  plum: {igpu: {label: n/a}, gpu: {chip: A-900}}\n"
                    "  fig: {igpu: {label: n/a, model: none, vram: 0}}\n", fields=fields)
    cards = [[(g["vendor"], g["name"]) for g in n["inventory"]["gpus"]] for n in copy["nodes"]]
    assert cards == [[(None, "A-900"), ("acme", None)], [], []] and copy["dropped"] == {"gpus.name": 1}


@pytest.mark.parametrize("first", ["{driver: acme-550}", "true", "{name: none}", "none"])
def test_a_card_that_says_nothing_gives_way_to_a_later_paths(lab, first):
    fields = {"gpus": {"each": ["gpu", "card"], "name": "name"}}
    copy = _of(lab, f"version: 3\nmachines: {{pear: {{gpu: {first}, card: {{name: A-900}}}}}}\n", fields=fields)
    assert [g["name"] for g in copy["nodes"][0]["inventory"]["gpus"]] == ["A-900"] and copy["dropped"] == {}


def test_a_planned_system_is_said_by_its_os_when_it_has_no_distribution():
    target = {"name": None, "when": None, "roles": [], "platform": {"os": "windows", "distro": None, "version": "11"}}
    assert machines._planned(target) == "planned: windows 11"


def test_a_list_may_name_its_machines_by_key_and_never_by_a_serial_number(lab):
    copy = _of(lab, "version: 3\nmachines: [{key: pear, kind: compute}]\n", key="key")
    assert [n["name"] for n in copy["nodes"]] == ["pear"]
    lab[2]({"orchard": {**SPEC, "nodes": "by_serial"}})
    assert "nodes: 'by_serial' names what never leaves" in _pin(lab)[1][0]


def test_disks_may_be_a_list_of_sizes_at_the_end_of_a_path_with_two_lists(lab):
    fields = {**SPEC["fields"], "disks": {"total": ["box.sizes[]", "box.bays[].disks[].size"], "unit": "GB"}}
    copy = _of(lab, "version: 3\nmachines: {pear: {box: {sizes: [500, ''], bays: [{disks: [{size: 1}, {size: 2}]}, "
                    "{disks: [{size: 3}]}]}}}\n", fields=fields)
    assert [d["total_bytes"] // 10**9 for d in copy["nodes"][0]["disks"]] == [500, 1, 2, 3] and copy["dropped"] == {}


def test_a_ref_or_a_file_git_cannot_be_given_is_refused_not_a_crash(lab):
    assert _pin(lab, ref="ma\0in")[0] is None
    lab[2]({"orchard": {**SPEC, "file": "site/\0x"}})
    assert "a path in the project's repository" in _pin(lab)[1][0]


def test_a_copy_may_lack_a_part_and_holds_no_mapping_where_a_value_is_written(lab):
    _pin(lab)
    f = machines.copy_file("orchard")
    good = json.loads(f.read_text(encoding="utf-8"))
    del good["nodes"][0]["disks"]
    f.write_text(json.dumps(good), encoding="utf-8")
    assert _doc(lab)["providers"][0]["state"] == "pinned"
    good["nodes"][0]["family"] = {"of": "pears"}
    f.write_text(json.dumps(good), encoding="utf-8")
    assert _doc(lab)["providers"][0]["state"] == "unreadable"
