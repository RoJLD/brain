"""The public-contract registry (brain.contracts, wi-brain-contract-registry; docs/formats.md, « The contract
registry »): every public contract declared once with its version, a lock the code must match, and the check that a
change to a declared contract carries its version and an ADR."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from brain import cli, contracts, declared, migrations, queue, schema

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


def _declare(monkeypatch, tmp_path, name: str, text: str) -> None:
    """A module of brain.declared for this test alone, the registry read again."""
    (tmp_path / f"{name}.py").write_text(text, encoding="utf-8")
    monkeypatch.setattr(declared, "__path__", [*declared.__path__, str(tmp_path)])
    monkeypatch.setattr(contracts, "_CACHE", [])
    monkeypatch.delitem(sys.modules, f"brain.declared.{name}", raising=False)


WIDGETS = """from brain.contracts import Contract, unversioned

CONTRACTS = (Contract("{id}", "output", "brain widgets --json", unversioned, lambda: ["a"]),)
"""


def test_a_new_contract_is_a_new_file_and_no_shared_line(monkeypatch, tmp_path):
    before = {c.id for c in contracts.registry()}
    _declare(monkeypatch, tmp_path, "zz_widgets", WIDGETS.format(id="widgets"))
    assert set(contracts.by_id()) - before == {"widgets"}


def test_an_id_declared_twice_is_refused(monkeypatch, tmp_path):
    _declare(monkeypatch, tmp_path, "zz_again", WIDGETS.format(id="queue"))
    with pytest.raises(ValueError, match="the contract queue is declared twice"):
        contracts.registry()


def test_every_schema_file_is_a_kind():
    assert set(schema.SCHEMAS) == {p.name.removesuffix(".schema.json") for p in schema.SCHEMA_DIR.glob("*.schema.json")}
    assert schema.SCHEMAS[:3] == schema.KINDS and len(set(schema.SCHEMAS)) == len(schema.SCHEMAS)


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


def _row(kind="interface", v=None, schema="", surface=None, split=False, where="w"):
    row = {"kind": kind, "where": where, "v": v, "schema": schema}
    if surface is not None:
        row["surface"] = surface
        row["digest"] = contracts.digest(surface)
    if split:
        row["split"] = True
    return row


def _write_lock(repo: Path, data: dict) -> None:
    """A lock v2 folder of ``data``'s entries (rows as :meth:`Contract.row` gives them), as --write lays it out."""
    folder = repo / LOCK
    if folder.is_dir():
        for f in sorted(folder.rglob("*.json"), reverse=True):
            f.unlink()
    for name, text in contracts.files(data).items():
        f = folder / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="\n")


def _write_legacy(repo: Path, data: dict) -> None:
    f = repo / contracts.LEGACY_PATH
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


QS = {"type": "object", "properties": {"v": {"const": 1}}}


def _queue_schema(repo: Path, schema_doc: dict) -> None:
    f = repo / contracts.PKG_PATH / "schemas/queue.schema.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(schema_doc), encoding="utf-8")


def test_the_command_reads_the_lock_at_ref_and_the_commit_messages(make_repo, capsys):
    repo = make_repo("engine", {"README.md": "x\n"})
    rc = cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo)])
    assert rc == 0 and "nothing to judge" in capsys.readouterr().out
    q = _row("output", 1, "schemas/queue.schema.json")
    _queue_schema(repo, QS)
    _write_lock(repo, _lock(queue=q))
    make_repo.commit(repo, msg="the registry")
    _queue_schema(repo, {**QS, "required": ["v"]})   # the schema moved: its digest, computed, moves with it
    rc = cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert rc == 1 and data["changes"][0]["need"].startswith("needs a 'Contract: queue v1")
    make_repo.commit(repo, msg="queue: a key\n\nContract: queue v1 adr-2026-12-01-queue-key")
    rc = cli.main(["contracts", "check", "--against", "HEAD~1", "--repo-dir", str(repo)])
    assert rc == 0 and "none unresolved" in capsys.readouterr().out
    assert cli.main(["contracts", "check", "--against", "nope", "--repo-dir", str(repo)]) == 2


def test_a_cli_part_moved_names_the_leaf(make_repo, capsys):
    repo = make_repo("engine", {"README.md": "x\n"})
    _write_lock(repo, _lock(cli=_row(surface={"": "--root", "graph": "", "graph export": "--out"}, split=True)))
    make_repo.commit(repo, msg="the registry")
    assert (repo / LOCK / "cli" / "graph.json").is_file() and (repo / LOCK / "cli" / "_root.json").is_file()
    _write_lock(repo, _lock(cli=_row(surface={"": "--root", "graph": "", "graph export": "--out --to"}, split=True)))
    rc = cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo)])
    out = capsys.readouterr().out
    assert rc == 1 and "changed 'graph export': --out -> --out --to" in out


def test_rewording_where_is_no_change():
    assert contracts.check(_lock(queue=Q1), _lock(queue={**Q1, "where": "brain queue --json, reworded"}), "") == []


def test_a_lock_deleted_by_the_change_is_refused_in_both_outputs(make_repo, capsys):
    repo = make_repo("engine", {"README.md": "x\n"})
    _write_lock(repo, _lock(cli=_row(surface={"q": "--json"})))
    make_repo.commit(repo, msg="the registry")
    for f in sorted((repo / LOCK).rglob("*.json")):
        f.unlink()
    (repo / LOCK).rmdir()
    assert cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo)]) == 2
    assert cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo), "--json"]) == 2


def test_the_migration_reads_the_single_file_lock_at_ref(make_repo, capsys):
    """A REF before lock v2 holds contracts.lock.json: read as lock v2 judges, so the move itself changes nothing,
    and a change made with it still needs its line."""
    repo = make_repo("engine", {"README.md": "x\n"})
    _queue_schema(repo, QS)
    old_q = {"kind": "output", "where": "w", "v": 1, "schema": "schemas/queue.schema.json",
             "digest": contracts.digest(contracts._prose_free(QS))}
    old_cli = {"kind": "interface", "where": "w", "v": None, "schema": "", "digest": contracts.digest({"q": ["--json"]}),
               "surface": {"q": "--json"}}   # v1 digested the surface as the code gave it, and showed it as a line
    _write_legacy(repo, {"v": 1, "contracts": {"queue": old_q, "cli": old_cli}})
    make_repo.commit(repo, msg="lock v1")
    (repo / contracts.LEGACY_PATH).unlink()
    _write_lock(repo, _lock(queue=_row("output", 1, "schemas/queue.schema.json"),
                            cli=_row(surface={"q": ["--json"]}, split=True)))
    rc = cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo)])
    assert rc == 0 and "0 changed" in capsys.readouterr().out
    _write_lock(repo, _lock(queue=_row("output", 1, "schemas/queue.schema.json"),
                            cli=_row(surface={"q": ["--json", "--all"]}, split=True)))
    assert cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo)]) == 1
    assert "changed 'q': --json -> --json --all" in capsys.readouterr().out


def test_this_engines_lock_v1_reads_as_its_lock_v2():
    """The real move: the registry's rows written in lock v1's shape (the digest of the raw surface) judge equal to
    the folder --write lays out, so the first check after the move finds no change."""
    v1 = {"v": 1, "contracts": {}}
    for c in contracts.registry():
        surface = c.surface()
        row = {"kind": c.kind, "where": c.where, "v": c.version(), "schema": c.schema, "digest": contracts.digest(surface)}
        if not c.schema:
            row["surface"] = contracts.shown(surface)
        v1["contracts"][c.id] = row
    before = contracts.read_lock(json.dumps(v1))
    assert contracts.check(before, contracts.read_folder(), "") == []


def test_a_newer_lock_or_a_broken_entry_is_not_judged(make_repo, capsys):
    repo = make_repo("engine", {"README.md": "x\n"})
    _write_lock(repo, _lock(cli=_row(surface={"q": "--json"})))
    (repo / LOCK / contracts.HEADER).write_text('{"v": 3}\n', encoding="utf-8")
    make_repo.commit(repo, msg="a newer engine's lock")
    assert cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo)]) == 2
    assert "newer than this engine's" in capsys.readouterr().err
    names = [contracts.HEADER, "a.json"]
    texts = {contracts.HEADER: '{"v": 2}', "a.json": "[1]"}
    with pytest.raises(contracts.LockError, match="not a JSON object"):
        contracts.read_tree(names, texts.get, lambda s: None)
    with pytest.raises(contracts.LockError, match="no _lock.json"):
        contracts.read_tree(["a.json"], texts.get, lambda s: None)
    split = {contracts.HEADER: '{"v": 2}', "c.json": '{"split": true}', "c/a.json": '{"x": "1"}',
             "c/b.json": '{"x": "2"}'}
    with pytest.raises(contracts.LockError, match="in another part"):
        contracts.read_tree(list(split), split.get, lambda s: None)


def test_unknown_entries_keys_and_files():
    """An entry this engine does not know is a contract like another (added, removed); an entry's unknown key is
    left out of the judgement; a file that is no entry is left out."""
    texts = {contracts.HEADER: '{"v": 2, "later": 1}',
             "x-later.json": '{"kind": "format", "v": 1, "schema": "", "surface": "s", "later": [1]}',
             "README.md": "not an entry", "_notes.json": "{}", "orphan/a.json": '{"k": "v"}'}
    lock = contracts.read_tree(list(texts), texts.get, lambda s: None)
    assert list(lock["contracts"]) == ["x-later"]
    assert "later" not in lock["contracts"]["x-later"]
    [c] = contracts.check(_lock(), lock, "")
    assert (c.id, c.change) == ("x-later", "added")


def test_a_schema_digest_is_computed_alike_from_its_file():
    for c in contracts.registry():
        if c.schema:
            text = (contracts.PKG / c.schema).read_text(encoding="utf-8")
            assert contracts.schema_digest(c.schema, text) == c.row()["digest"], c.id
    with pytest.raises(contracts.LockError, match="no such file"):
        contracts.schema_digest("schemas/x.schema.json", None)
    with pytest.raises(contracts.LockError, match="does not parse"):
        contracts.schema_digest("schemas/x.schema.json", "{not json")
    with pytest.raises(contracts.LockError, match="does not parse"):
        contracts.schema_digest("templates/schemas/default.yaml", "a: [unclosed")


def test_a_schema_missing_or_broken_at_ref_is_not_judged(make_repo, capsys):
    """A lock entry whose schema file is gone, or does not parse, at REF: exit 2, never an empty digest on both sides
    that would hide a change (review of wi-brain-engine-hot-files)."""
    repo = make_repo("engine", {"README.md": "x\n"})
    _write_lock(repo, _lock(queue=_row("output", 1, "schemas/queue.schema.json")))
    make_repo.commit(repo, msg="a lock naming a schema the tree lacks")
    assert cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo)]) == 2
    assert "no such file" in capsys.readouterr().err
    _queue_schema(repo, QS)
    (repo / contracts.PKG_PATH / "schemas/queue.schema.json").write_text("{broken", encoding="utf-8")
    make_repo.commit(repo, msg="a schema that does not parse")
    assert cli.main(["contracts", "check", "--against", "HEAD", "--repo-dir", str(repo)]) == 2
    assert "does not parse" in capsys.readouterr().err


def test_a_stale_lock_is_named_and_write_puts_it_right(tmp_path):
    folder = tmp_path / "contracts.lock"
    assert contracts.write(folder) and contracts.stale(folder) == []
    assert contracts.write(folder) == []   # idempotent
    part = folder / "cli" / "queue.json"
    part.write_text(part.read_text(encoding="utf-8").replace("--json", "--jsn"), encoding="utf-8")
    (folder / "gone.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "contracts.lock.json").write_text("{}\n", encoding="utf-8")
    assert contracts.stale(folder) == ["cli", "contracts.lock.json", "gone"]
    changed = contracts.write(folder)
    assert set(changed) == {"cli/queue.json", "gone.json", "contracts.lock.json"}
    assert contracts.stale(folder) == [] and not (tmp_path / "contracts.lock.json").exists()


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=60)


def test_two_branches_that_change_the_lock_merge_without_a_conflict(make_repo):
    """LC-1's measure (wi-brain-engine-hot-files): two PRs, one adding a command and one a flag of another, a third
    changing a schema contract's file, merge into one another as git merges them, and the merged folder is the lock
    of both changes."""
    base = {"": "--root", "graph": "", "graph export": "--out", "wave": "", "wave plan": "--json"}
    repo = make_repo("engine", {"README.md": "x\n"})
    _queue_schema(repo, QS)
    q = _row("output", 1, "schemas/queue.schema.json")
    _write_lock(repo, _lock(cli=_row(surface=base, split=True), queue=q))
    make_repo.commit(repo, msg="base")
    _git(repo, "checkout", "-q", "-b", "a")
    _write_lock(repo, _lock(cli=_row(surface={**base, "wave retro": "--json"}, split=True), queue=q))
    make_repo.commit(repo, msg="a: wave retro")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "checkout", "-q", "-b", "b")
    _write_lock(repo, _lock(cli=_row(surface={**base, "graph export": "--out --to", "msg": "--json"}, split=True),
                            queue=q))
    _queue_schema(repo, {**QS, "required": ["v"]})
    make_repo.commit(repo, msg="b: graph export --to, msg, queue key")
    merged = _git(repo, "merge", "-q", "--no-edit", "a")
    assert merged.returncode == 0, merged.stdout + merged.stderr
    lock = contracts.read_folder(repo / LOCK)
    assert lock["contracts"]["cli"]["surface"] == {**base, "wave retro": "--json", "graph export": "--out --to",
                                                   "msg": "--json"}


def test_research_graph_cli_and_its_layers_are_contracts():
    s = contracts.research_graph_surface()
    assert "--write" in s["layers upgrade"] and "--store" in s[""]
    import argparse
    assert argparse.ArgumentParser.parse_args.__name__ == "parse_args"   # put back after the capture
    layers = contracts.graph_layers()
    assert layers["decisions"].startswith("v2 ") and set(layers) >= {"work", "decisions"}


def test_a_surface_is_digested_as_it_is_never_as_shown():
    """A list item that holds a space is no other surface than two items (review of wi-brain-engine-hot-files): the
    digest is the surface's own, so the check sees the change."""
    a = _row("format", 1, surface={"sections": ["not done", "x"]})
    b = _row("format", 1, surface={"sections": ["not", "done", "x"]})
    assert contracts.shown(a["surface"]) == contracts.shown(b["surface"])
    files = contracts.files(_lock(leftovers=b))
    lock = contracts.read_tree(list(files), files.get, lambda s: None)
    [c] = contracts.check(_lock(leftovers=a), lock, "")
    assert (c.id, c.change) == ("leftovers", "changed")
    assert json.loads(files["leftovers.json"])["surface"] == {"sections": ["not", "done", "x"]}
