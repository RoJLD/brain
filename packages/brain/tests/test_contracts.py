"""The public-contract registry (brain.contracts, wi-brain-contract-registry; docs/formats.md, « The contract
registry »): every public contract declared once with its version, a lock the code must match, and the check that a
change to a declared contract carries its version and an ADR."""

import json
from pathlib import Path

from brain import cli, contracts, migrations, queue, schema

LOCK = contracts.LOCK_PATH


def test_every_schema_and_every_migrated_format_is_a_contract():
    reg = contracts.by_id()
    assert len(reg) == len(contracts.registry()), "a contract id given twice"
    schemas = {c.schema for c in contracts.registry() if c.schema}
    assert {f"schemas/{name}.schema.json" for name in schema.SCHEMAS} <= schemas
    assert {f"state-{f.id}" for f in migrations.FORMATS if f.id != "config"} <= set(reg)
    for c in contracts.registry():
        assert c.kind in contracts.KINDS
        assert c.version() is None or (isinstance(c.version(), int) and c.version() >= 1)
        if c.schema:
            assert (contracts.LOCK.parent / c.schema).is_file(), c.schema


def test_versions_come_from_their_one_source():
    reg = contracts.by_id()
    assert reg["queue"].version() == queue.V
    assert reg["config"].version() == schema.known_v("config")
    assert reg["state-usage"].version() == migrations.BY_ID["usage"].known()
    assert reg["cli"].version() is None and reg["projects"].version() is None


def test_the_lock_matches_the_code():
    assert contracts.stale() == [], "a public contract changed: brain contracts --write, then a Contract: line"


def test_prose_is_not_a_contract_but_a_key_is():
    base = {"type": "object", "description": "x", "properties": {"v": {"const": 1, "title": "t"}}}
    assert contracts.digest(contracts._prose_free(base)) == contracts.digest(
        contracts._prose_free({**base, "description": "y", "$comment": "z"}))
    assert contracts.digest(contracts._prose_free(base)) != contracts.digest(
        contracts._prose_free({**base, "required": ["v"]}))


def test_the_cli_surface_names_leaves_flags_and_positionals():
    s = contracts.cli_surface()
    assert "--json" in s["queue"] and "--version" in s[""]
    assert "<id>" in s["queue done"]
    assert s["contracts check"] == sorted(["--against", "--repo-dir", "--pr-body", "--json", "--project"])


def _lock(**entries) -> dict:
    return {"v": 1, "contracts": entries}


Q1 = {"kind": "output", "v": 1, "schema": "schemas/queue.schema.json", "digest": "a"}
CLI = {"kind": "interface", "v": None, "schema": "", "digest": "c", "surface": {"queue": "--json", "x": "--a"}}


def test_no_lock_at_the_base_judges_nothing_and_no_change_needs_nothing():
    assert contracts.check(None, _lock(queue=Q1), "") == []
    assert contracts.check(_lock(queue=Q1), _lock(queue=Q1), "") == []


def test_a_change_needs_its_version_and_an_adr():
    after = _lock(queue={**Q1, "digest": "b"})
    [c] = contracts.check(_lock(queue=Q1), after, "")
    assert c.change == "changed" and not c.resolved and "Contract: queue v1 adr-" in c.need
    [c] = contracts.check(_lock(queue=Q1), after, "Contract: queue v1 adr-2026-12-01-queue-key")
    assert c.resolved == "Contract: queue v1 adr-2026-12-01-queue-key"
    for wrong in ("Contract: queue v2 adr-2026-12-01-x", "Contract: queue v1 TBD", "Contract: queue adr-2026-x"):
        [c] = contracts.check(_lock(queue=Q1), after, wrong)
        assert not c.resolved, wrong


def test_a_bumped_version_is_named_and_never_goes_down():
    after = _lock(queue={**Q1, "v": 2, "digest": "b"})
    [c] = contracts.check(_lock(queue=Q1), after, "- Contract: queue v2 adr-2026-12-01-queue-v2\n")
    assert c.resolved and c.v == (1, 2)
    [c] = contracts.check(after, _lock(queue=Q1), "Contract: queue v1 adr-2026-12-01-back")
    assert not c.resolved and "never goes down" in c.need


def test_an_unversioned_contract_names_its_adr_alone_and_says_what_moved():
    after = _lock(cli={**CLI, "digest": "d", "surface": {"queue": "--json --all", "y": "--b"}})
    [c] = contracts.check(_lock(cli=CLI), after, "contract: cli adr-2026-12-01-brain-x")
    assert c.resolved
    assert c.detail == ["removed 'x'", "added 'y'", "changed 'queue': --json -> --json --all"]


def test_added_and_removed_contracts_are_changes_too():
    found = contracts.check(_lock(queue=Q1), _lock(cli=CLI), "Contract: cli adr-2026-12-01-a")
    assert [(c.id, c.change, bool(c.resolved)) for c in found] == [("cli", "added", True), ("queue", "removed", False)]


def _write_lock(repo: Path, data: dict) -> None:
    f = repo / LOCK
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(contracts.lock_text(data), encoding="utf-8", newline="\n")


def test_the_command_reads_the_lock_at_ref_and_the_commit_messages(make_repo, capsys):
    repo = make_repo("engine", {"README.md": "x\n"})
    rc = cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo)])
    assert rc == 0 and "nothing to judge" in capsys.readouterr().out
    _write_lock(repo, _lock(queue=Q1))
    make_repo.commit(repo, msg="the registry")
    _write_lock(repo, _lock(queue={**Q1, "digest": "b"}))
    rc = cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert rc == 1 and data["changes"][0]["need"].startswith("needs a 'Contract: queue v1")
    make_repo.commit(repo, msg="queue: a key\n\nContract: queue v1 adr-2026-12-01-queue-key")
    rc = cli.main(["contracts", "check", "--against", "HEAD~1", "--repo-dir", str(repo)])
    assert rc == 0 and "none unresolved" in capsys.readouterr().out
    assert cli.main(["contracts", "check", "--against", "nope", "--repo-dir", str(repo)]) == 2


def test_rewording_where_is_no_change():
    assert contracts.check(_lock(queue=Q1), _lock(queue={**Q1, "where": "brain queue --json, reworded"}), "") == []


def test_a_lock_deleted_by_the_change_is_refused_in_both_outputs(make_repo, capsys):
    repo = make_repo("engine", {"README.md": "x\n"})
    _write_lock(repo, _lock(queue=Q1))
    make_repo.commit(repo, msg="the registry")
    (repo / LOCK).unlink()
    assert cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo)]) == 2
    assert cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo), "--json"]) == 2


def test_a_stale_lock_is_named(tmp_path):
    lock = tmp_path / "contracts.lock.json"
    lock.write_text(contracts.lock_text(), encoding="utf-8")
    assert contracts.stale(lock) == []
    data = contracts.lock()
    data["contracts"]["cli"]["digest"] = "0"
    lock.write_text(contracts.lock_text(data), encoding="utf-8")
    assert contracts.stale(lock) == ["cli"]


def test_research_graph_cli_and_its_layers_are_contracts():
    s = contracts.research_graph_surface()
    assert "--write" in s["layers upgrade"] and "--store" in s[""]
    import argparse
    assert argparse.ArgumentParser.parse_args.__name__ == "parse_args"   # put back after the capture
    layers = contracts.graph_layers()
    assert layers["decisions"].startswith("v3 ") and set(layers) >= {"work", "decisions"}
