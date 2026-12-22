"""brain config list, get, set and unset: config.json's settings contract (wi-brain-config-settings-contract)."""

import json

import pytest
from brain import cli, config, configset, paths


def _brain(tmp_path, monkeypatch, cfg, text=None):
    """A personal brain at tmp_path/brain whose config.json is ``cfg`` written with indent 2 (or ``text`` as is)."""
    root = tmp_path / "brain"
    (root / "notes" / "graph").mkdir(parents=True)
    (root / "notes" / "graph" / "schema.yaml").write_text("owner: Ada\nnode_types: [WorkItem]\n", encoding="utf-8")
    (root / "projects.yaml").write_text("mine: {root: .}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.setenv("BRAIN_CONFIG", str(root / config.FILE))
    f = root / config.FILE
    f.write_bytes((text if text is not None else json.dumps(cfg, indent=2, ensure_ascii=False) + "\n").encode())
    return root


CFG = {"v": 1, "identity": {"owner": "Ada", "display_name": "Ada L."}, "registry": "projects.yaml",
       "tidy": {"auto": True}, "public": {"repos": ["someone/brain"], "deny": {"hosts": ["box1"]}},
       "brief": {"ceiling": "400k", "done": "Définition de fini"}, "usage": {"guard": {"warn": 80}}}


def _run(root, *argv):
    return cli.main(["--root", str(root), "config", *argv])


def _json(capsys):
    return json.loads(capsys.readouterr().out)


def test_list_gives_every_key_of_the_contract_with_its_facts(tmp_path, monkeypatch, capsys):
    root = _brain(tmp_path, monkeypatch, CFG)
    assert _run(root, "list", "--json") == 0
    rows = {r["key"]: r for r in _json(capsys)["keys"]}
    assert set(rows) == {k for k, _ in config.keys()}   # the registry behind --keys
    assert rows["tidy.auto"] == {"key": "tidy.auto", "value": True, "default": True, "source": "config.json",
                                 "kind": "bool", "allowed": None, "purpose": rows["tidy.auto"]["purpose"],
                                 "masked": False, "owner_only": False, "settable": True}
    assert rows["brief.ceiling"]["kind"] == "enum" and rows["brief.ceiling"]["allowed"] == ["400k", "600k", "800k", "1M"]
    assert rows["usage.guard.warn"]["kind"] == "number" and rows["usage.guard.warn"]["value"] == 80
    assert rows["branches.idle_days"] == {**rows["branches.idle_days"], "kind": "int", "value": None,
                                          "default": 14, "source": "default"}
    assert rows["memory"]["kind"] == "path" and rows["memory"]["default"] == "memory"
    assert rows["public.repos"]["kind"] == "list" and rows["hosts"]["kind"] == "object"
    assert rows["floor.refuse"]["owner_only"] and not rows["floor.refuse"]["settable"]
    assert rows["tidy.auto"]["purpose"].startswith("true (the default): brain refresh first applies")


def test_personal_values_are_masked_in_text_and_json(tmp_path, monkeypatch, capsys):
    root = _brain(tmp_path, monkeypatch, {**CFG, "engine": {"repo": "someone/brain", "pin": "v0.2.0",
                                                             "clone": "D:/work/engine"},
                                         "scopes": "D:/work/scopes.yaml"})   # a path key's absolute value: masked
    assert _run(root, "list", "--json") == 0
    out = capsys.readouterr().out
    rows = {r["key"]: r for r in json.loads(out)["keys"]}
    for secret in ("Ada L.", "box1", "someone/brain", "D:/work"):
        assert secret not in out, secret
    assert rows["identity.owner"]["value"] == configset.MASK and rows["identity.owner"]["masked"]
    assert rows["public"]["value"]["deny"] == configset.MASK and rows["engine"]["value"]["pin"] == "v0.2.0"
    assert _run(root, "list") == 0
    text = capsys.readouterr().out
    for secret in ("Ada L.", "box1", "someone/brain", "D:/work"):
        assert secret not in text, secret
    assert "public.deny.hosts <masked> (list" in text
    assert "rules       0 items (list, default)" in text and "tidy        1 key (object" in text   # counted
    assert _run(root, "get", "identity.display_name") == 0 and configset.MASK in capsys.readouterr().out


def test_get_one_key_and_an_unknown_key(tmp_path, monkeypatch, capsys):
    root = _brain(tmp_path, monkeypatch, CFG)
    assert _run(root, "get", "brief.ceiling", "--json") == 0
    got = _json(capsys)
    assert got["key"] == "brief.ceiling" and got["value"] == "400k" and got["source"] == "config.json"
    assert _run(root, "get", "tidy.auto") == 0 and "true (bool, config.json)" in capsys.readouterr().out
    assert _run(root, "get", "colour") == 1
    assert "colour: not a key of config.json's contract" in capsys.readouterr().err


def test_set_is_a_plan_that_writes_nothing(tmp_path, monkeypatch, capsys):
    root = _brain(tmp_path, monkeypatch, CFG)
    f = root / config.FILE
    before = f.read_bytes()
    assert _run(root, "set", "tidy.auto", "false") == 0
    assert "tidy.auto: true -> false (plan: nothing written; --apply writes it)" in capsys.readouterr().out
    assert _run(root, "set", "branches.idle_days", "21", "--json") == 0
    plan = _json(capsys)
    assert plan["from"] is None and plan["to"] == 21 and plan["applied"] is False and plan["changed"]
    assert f.read_bytes() == before and not list(paths.ledger_dir().glob("config-*.jsonl"))


@pytest.mark.parametrize("argv, says", [
    (["set", "tidy.auto", "yes"], "tidy.auto is true or false, not 'yes'"),
    (["set", "branches.idle_days", "2.5"], "branches.idle_days is a whole number, not '2.5'"),
    (["set", "brief.ceiling", "2M"], "brief.ceiling is one of 400k, 600k, 800k, 1M, not '2M'"),
    (["set", "floor.refuse", "true"], "floor.refuse is owner-only (floor.*"),
    (["set", "identity.kind", "team"], "identity.kind is owner-only (identity.*"),
    (["set", "engine.pin", "v9.9.9"], "engine.pin is owner-only (engine.pin"),
    (["unset", "guards.owner_strict"], "guards.owner_strict is owner-only"),
    (["set", "public.repos", "x/y"], "public.repos is owner-only"),
    (["set", "rules", "a.md"], "rules is a list: edit config.json by a PR"),
    (["set", "overlap.roots", "a"], "overlap.roots is a list: edit config.json by a PR"),
    (["unset", "brief.classes"], "brief.classes is an object: edit config.json by a PR"),
])
def test_refusals_name_the_key_and_write_nothing(tmp_path, monkeypatch, capsys, argv, says):
    root = _brain(tmp_path, monkeypatch, CFG)
    before = (root / config.FILE).read_bytes()
    assert _run(root, *argv, "--apply") == 1
    assert says in capsys.readouterr().err
    assert (root / config.FILE).read_bytes() == before and not list(paths.ledger_dir().glob("config-*.jsonl"))


def test_a_change_that_breaks_the_whole_file_check_is_refused(tmp_path, monkeypatch, capsys):
    root = _brain(tmp_path, monkeypatch, CFG)
    before = (root / config.FILE).read_bytes()
    assert _run(root, "set", "memory", "nowhere", "--apply") == 1   # a declared path that does not exist
    assert "config.json: memory 'nowhere' does not exist" in capsys.readouterr().err
    assert _run(root, "set", "usage.guard.warn", "150", "--apply", "--json") == 1   # the schema's maximum
    assert "usage.guard.warn: above 100" in _json(capsys)["error"]
    assert (root / config.FILE).read_bytes() == before


def test_apply_round_trip_is_byte_identical_and_logged(tmp_path, monkeypatch, capsys):
    """CRLF, a BOM, non-ASCII and a one-line object: a set then a set back leaves the file byte for byte."""
    text = ('{\r\n    "v": 1,\r\n    "identity": {"owner": "Ada"},\r\n    "brief": {\r\n        "ceiling": "400k",\r\n'
            '        "done": "Définition de fini"\r\n    },\r\n    "tidy": {"auto": true}\r\n}\r\n')
    root = _brain(tmp_path, monkeypatch, None, text="\ufeff" + text)
    f = root / config.FILE
    original = f.read_bytes()
    assert _run(root, "set", "brief.ceiling", "600k", "--apply") == 0
    assert "brief.ceiling: \"400k\" -> \"600k\" (written; logged to" in capsys.readouterr().out
    assert f.read_bytes() == original.replace(b'"400k"', b'"600k"')
    assert _run(root, "set", "tidy.auto", "false", "--apply") == 0
    assert b'"tidy": {"auto": false}' in f.read_bytes()
    assert _run(root, "set", "brief.ceiling", "400k", "--apply") == 0
    assert _run(root, "set", "tidy.auto", "true", "--apply") == 0
    assert f.read_bytes() == original
    capsys.readouterr()
    assert _run(root, "set", "tidy.auto", "true", "--apply") == 0   # nothing to change: nothing written or logged
    assert "(nothing to change)" in capsys.readouterr().out
    lines = [json.loads(x) for log in paths.ledger_dir().glob("config-*.jsonl")
             for x in log.read_text(encoding="utf-8").splitlines()]
    assert [(x["action"], x["key"], x["from"], x["to"]) for x in lines] == [
        ("set", "brief.ceiling", "400k", "600k"), ("set", "tidy.auto", True, False),
        ("set", "brief.ceiling", "600k", "400k"), ("set", "tidy.auto", False, True)]
    assert all(x["time"].endswith("Z") for x in lines)


def test_set_a_new_key_then_unset_it_is_byte_identical(tmp_path, monkeypatch, capsys):
    """A key config.json does not hold is added in the layout of its object, its missing parents made; unset removes
    it and the objects it leaves empty, so the default applies again."""
    root = _brain(tmp_path, monkeypatch, CFG)
    f = root / config.FILE
    original = f.read_bytes()
    assert _run(root, "set", "branches.archive.retention_days.merged", "forever", "--apply") == 0
    assert _run(root, "set", "usage.guard.critical", "90", "--apply") == 0
    data = json.loads(f.read_text(encoding="utf-8"))
    assert data["branches"] == {"archive": {"retention_days": {"merged": "forever"}}}
    assert data["usage"]["guard"] == {"warn": 80, "critical": 90} and list(data)[-1] == "branches"
    assert f.read_text(encoding="utf-8") == json.dumps({**CFG, "usage": {"guard": {"warn": 80, "critical": 90}},
                                                        "branches": data["branches"]}, indent=2,
                                                       ensure_ascii=False) + "\n"
    capsys.readouterr()
    assert _run(root, "unset", "usage.guard.critical") == 0   # a plan
    assert "usage.guard.critical: 90 -> - (default null) (plan" in capsys.readouterr().out
    assert _run(root, "unset", "usage.guard.critical", "--apply") == 0
    capsys.readouterr()
    assert _run(root, "unset", "branches.archive.retention_days.merged", "--apply", "--json") == 0
    assert _json(capsys)["applied"] is True
    assert f.read_bytes() == original
    assert _run(root, "unset", "branches.idle_days", "--apply") == 0   # absent already: nothing to change
    assert "(nothing to change)" in capsys.readouterr().out and f.read_bytes() == original


def test_the_contract_data_names_only_known_keys():
    """Every pattern of config.settings.json names a key of config.schema.json, or a key under one."""
    known = set(configset.registry())
    data = configset.settings()
    for section in ("owner_only", "masked", "paths"):
        for p in data[section]["keys"]:
            base = p[:-2] if p.endswith(".*") else p
            assert base in known, (section, p)
    for k in data["paths"]["keys"]:
        assert configset.setting(k).kind == "path", k


def test_guards_archive_waits_is_a_key_of_the_schema(tmp_path, monkeypatch, capsys):
    """wi-brain-archive-waits-schema: guards.archive_waits (the archive gate, ARC-2) is a key of config.json's schema,
    a boolean off by default and owner-only like every guards.* key: config.json holding it true passes the check and
    turns the gate on, a config.json without it (as 0.10.0 wrote it) still passes with the gate off, a value that is
    not a boolean fails the check, and brain config set refuses it as owner-only, never as an unknown key."""
    from brain import guards
    root = _brain(tmp_path, monkeypatch, CFG)   # no guards section: the store as the previous release wrote it
    assert _run(root, "--check") == 0 and not guards.archive_waits_on()
    capsys.readouterr()
    assert _run(root, "get", "guards.archive_waits", "--json") == 0
    got = _json(capsys)
    assert (got["kind"], got["value"], got["default"], got["source"]) == ("bool", None, False, "default")
    assert got["owner_only"] and not got["settable"]
    assert _run(root, "set", "guards.archive_waits", "true", "--apply") == 1
    err = capsys.readouterr().err
    assert "guards.archive_waits is owner-only" in err and "not a key" not in err

    root = _brain(tmp_path / "on", monkeypatch, {**CFG, "guards": {"archive_waits": True}})   # the owner's PR turns it on
    assert _run(root, "--check") == 0 and guards.archive_waits_on()
    capsys.readouterr()
    assert _run(root, "get", "guards.archive_waits", "--json") == 0
    got = _json(capsys)
    assert (got["value"], got["source"]) == (True, "config.json")

    root = _brain(tmp_path / "bad", monkeypatch, {**CFG, "guards": {"archive_waits": "yes"}})
    capsys.readouterr()
    assert _run(root, "--check") == 1
    assert "error: config.json.guards.archive_waits: expected boolean, got str" in capsys.readouterr().out
    assert not guards.archive_waits_on()   # what the gate reads stays off: only true turns it on


def test_a_repos_own_ci_wait_seconds_is_a_key_of_the_schema(tmp_path, monkeypatch, capsys):
    """wi-brain-ship-ci-wait-engine: merge.repos.<owner/name>.ci_wait_seconds passes the check from 0 to 7200; past
    7200, or a string, fails it."""
    for i, (value, ok) in enumerate(((2700, True), (0, True), (7200, True), (7201, False), ("2700", False))):
        cfg = {**CFG, "merge": {"repos": {"someone/brain": {"ci_wait_seconds": value}}}}
        root = _brain(tmp_path / str(i), monkeypatch, cfg)
        capsys.readouterr()
        assert _run(root, "--check") == (0 if ok else 1), (value, capsys.readouterr().out)
        if not ok:
            assert "merge.repos.someone/brain.ci_wait_seconds" in capsys.readouterr().out


def test_merge_review_signers_is_a_key_of_the_schema(tmp_path, monkeypatch, capsys):
    """wi-brain-ship-stamps-across-machines: merge.review_signers, GitHub logins whose brain/review status the gate
    trusts; a login GitHub would not allow, or another type, fails the check."""
    for i, (value, ok) in enumerate(((["someone", "a-bot"], True), ([], True), (["two words"], False),
                                     ("someone", False))):
        root = _brain(tmp_path / str(i), monkeypatch, {**CFG, "merge": {"review_signers": value}})
        capsys.readouterr()
        assert _run(root, "--check") == (0 if ok else 1), (value, capsys.readouterr().out)


def test_the_old_flags_still_work(tmp_path, monkeypatch, capsys):
    root = _brain(tmp_path, monkeypatch, CFG)
    assert _run(root, "--json") == 0 and _json(capsys)["errors"] == []
    assert _run(root, "--keys") == 0 and "identity.owner" in capsys.readouterr().out
    assert _run(root, "--check") == 0
