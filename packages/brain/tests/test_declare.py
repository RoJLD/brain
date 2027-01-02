"""wi-brain-cli-surface-declarations: what each command declares it does (brain.commands._declare)."""

import argparse
import json
import types
from collections import Counter

import pytest

from brain import cli, contracts, mcpserver, plugins
from brain.commands import _declare, _registry


def _module(table, options=("--json",), **more):
    """A command module `fake` with a leaf `fake see` (``options``), a group that runs bare, and its DECLARE."""
    def register(sub, ctx):
        me = sub.add_parser("fake", aliases=["fk"])
        me.add_argument("--each", action="store_true")
        see = me.add_subparsers(dest="c").add_parser("see")
        see.add_argument("id")
        for o in options:
            see.add_argument(o, action="store_true")

    return types.SimpleNamespace(__name__="brain.commands.fake", register=register, run=lambda a, r: 0, DECLARE=table,
                                 **more)


def _read(mod):
    """(its forms by path, its faults)"""
    parser = argparse.ArgumentParser()
    mod.register(parser.add_subparsers(), _registry.Context("", ""))
    return {f.path: f for f in _declare.forms(mod, parser)}, _declare.faults(mod, parser)


READ = {"kind": "read", "expose": "graph"}


def test_a_form_is_a_leaf_a_bare_group_or_a_split_value_and_never_an_alias():
    found, wrong = _read(_module({"fake": READ, "fake see": READ}))
    assert list(found) == ["fake", "fake see"] and wrong == []
    see = found["fake see"]
    assert see.toolset == "graph" and see.offers == ("--json", "<id>") and see.output == "json"
    assert see.above == ("--each",)
    usage = {f.path: f for f in _declare.leaves([_registry.module_of("usage")])}
    assert set(usage) == {"usage", "usage quota", "usage guard", "usage allow"}
    assert "<what>" not in usage["usage"].offers   # else a read tool could be asked for usage allow
    assert "--observe" not in usage["usage quota"].offers and "--project" in usage["usage quota"].offers


@pytest.mark.parametrize(("entry", "why"), [
    ({"kind": "measure", "expose": "audit"}, "kind 'measure' is none of"),
    ({**READ, "needs": ["network"]}, "unknown field needs"),
    ({"kind": "read", "expose": "no:"}, "gives no reason"),
    ({"kind": "read", "expose": "network"}, "is no family"),
    ({"kind": "read"}, "no expose"),
    ({"expose": "graph"}, "no kind"),
    ({**READ, "long": "yes"}, "long 'yes' is not True or False"),
    ({**READ, "output": "xml"}, "output 'xml' is none of"),
    ({**READ, "flags": {"--gone": "write"}}, "its parser does not have"),
    ({**READ, "flags": {"--json": "loud"}}, "--json is 'loud'"),
    ({**READ, "flags": ["--json"]}, "flags is not a table"),
    ({"kind": ["read"], "expose": ["graph"]}, "kind ['read'] is none of"),
    ("read", "its entry is not a table"),
])
def test_a_wrong_entry_is_never_offered_says_why_and_fails_the_check(entry, why):
    found, wrong = _read(_module({"fake": READ, "fake see": entry}))
    f = found["fake see"]
    assert why in f.reason and f.toolset == "" and f.offers == () and _declare.kind_of(f, []) == ""
    assert _declare.state(f, ())[0] == "closed"
    assert any(why in line for line in wrong)
    assert found["fake"].toolset == "graph"   # its neighbour stands


def test_a_form_with_no_entry_is_closed_and_the_check_gives_the_line_to_paste():
    found, wrong = _read(_module({"fake": READ, "fake gone": READ}))
    assert _declare.state(found["fake see"], ()) == ("closed", "not declared")
    assert wrong[0].startswith("fake: 'fake see' is not declared. Add to DECLARE in commands/fake.py:\n")
    assert wrong[0].endswith('"fake see": {"kind": "<read|propose|write|owner|interactive|hook>", '
                             '"expose": "<family>"},')
    assert wrong[1:] == ["fake: DECLARE names 'fake gone', which its parser does not have"]
    undeclared = _module({})
    del undeclared.DECLARE
    assert _read(undeclared)[1] == []   # a module with no table passes until every one has its own


@pytest.mark.parametrize(("more", "why"), [({"DECLARE_V": 2}, "v2 is a newer brain's, this one reads v1: brain update"),
                                           ({"DECLARE_V": "1"}, "is not a version")])
def test_a_table_of_another_version_offers_none_of_its_forms(more, why):
    found, wrong = _read(_module({"fake": READ, "fake see": READ}, **more))
    assert all(why in f.reason and not f.offers for f in found.values()) and len(wrong) == 1 and why in wrong[0]
    found, wrong = _read(_module(["fake"]))
    assert all(f.reason == "DECLARE is not a table" for f in found.values()) and len(wrong) == 1


def test_an_option_whose_name_says_it_writes_must_be_mentioned():
    table = {"fake": READ, "fake see": dict(READ)}
    wrong = _read(_module(table, options=("--json", "--write")))[1]
    assert wrong == ["fake: 'fake see' is a read with --write, which its flags do not mention"]
    table["fake see"]["flags"] = {"--write": "write"}
    found, wrong = _read(_module(table, options=("--json", "--write")))
    assert wrong == [] and found["fake see"].offers == ("--json", "<id>")   # the read tool hides it


def test_the_kind_of_a_call_is_the_strongest_its_options_give():
    table = {"fake": {**READ, "flags": {"--each": "write"}},
             "fake see": {**READ, "flags": {"--write": "write", "--apply": "owner", "--json": "read"}}}
    see = _read(_module(table, options=("--json", "--write", "--apply")))[0]["fake see"]
    for words, kind in (([], "read"), (["x", "--write"], "write"), (["--wri"], "write"), (["--write=1"], "write"),
                        (["--json", "--ap", "--write"], "owner"), (["--each"], "write"), (["--other"], "read")):
        assert _declare.kind_of(see, words) == kind, words
    update, = _declare.leaves([_registry.module_of("update")])
    assert _declare.kind_of(update, []) == "owner" and _declare.kind_of(update, ["--check"]) == "read"
    usage = {f.path: f for f in _declare.leaves([_registry.module_of("usage")])}
    assert _declare.kind_of(usage["usage allow"], ["--rescan"]) == "owner"   # a form above never weakens it


def test_an_offered_read_that_may_reach_another_project_says_so():
    """The personal sphere is a project among the others: `--all` prints its items' titles."""
    def read(entry):
        return _read(_module({"fake": READ, "fake see": entry}, options=("--all",)))

    line, = read(READ)[1]
    assert "'fake see' is offered with --all, which may read other projects" in line
    for entry in ({**READ, "hide": ("--all",)}, {**READ, "flags": {"--all": "read"}},
                  {"kind": "read", "expose": "no: a reason"}):
        assert read(entry)[1] == []
    rows = _declare.document()["leaves"]
    for path in ("mcp tools", "next", "queue", "resume", "status", "usage", "usage quota", "milestone suggest",
                 "spec activate"):
        assert not {"--all", "--scope", "--deny"} & set(rows[path]["offers"]), path


def test_a_hidden_option_is_never_shown_and_one_the_parser_lacks_is_a_fault():
    table = {"fake": {**READ, "hide": ["--each"]}, "fake see": {**READ, "hide": ("--json",)}}
    found, wrong = _read(_module(table))
    assert wrong == [] and found["fake"].offers == () and found["fake see"].offers == ("<id>",)
    for hide, why in ((["--nope"], "it hides '--nope'"), ("--json", "hide is not a list")):
        found, wrong = _read(_module({**table, "fake see": {**READ, "hide": hide}}))
        assert found["fake see"].reason.startswith(why) and any(why in line for line in wrong)


def test_every_spelling_of_an_option_has_its_kind():
    def register(sub, ctx):
        see = sub.add_parser("see")
        see.add_argument("-w", "--write", action="store_true")

    mod = types.SimpleNamespace(__name__="brain.commands.see", register=register,
                                DECLARE={"see": {**READ, "flags": {"--write": "write"}}})
    found, wrong = _read(mod)
    assert wrong == [] and found["see"].offers == ()
    assert _declare.kind_of(found["see"], ["-w"]) == "write"


def test_an_owners_value_left_inside_an_offered_form_is_listed():
    usage = _registry.module_of("usage")
    table = {"usage": {**READ, "flags": {"--rescan": "read", "--observe": "write"}, "hide": ("--all", "--scope")}}
    mod = types.SimpleNamespace(__name__=usage.__name__, register=usage.register, DECLARE=table)
    line, = _read(mod)[1]
    assert "takes 'allow'" in line and '"usage allow": {"kind": "owner"}' in line


def test_the_opposite_of_a_weaker_option_keeps_the_forms_kind():
    def register(sub, ctx):
        sub.add_parser("go").add_argument("--dry-run", action=argparse.BooleanOptionalAction)

    mod = types.SimpleNamespace(__name__="brain.commands.go", register=register,
                                DECLARE={"go": {"kind": "write", "expose": "graph", "flags": {"--dry-run": "read"}}})
    form = _read(mod)[0]["go"]
    assert _declare.kind_of(form, ["--dry-run"]) == "read" and _declare.kind_of(form, ["--no-dry-run"]) == "write"


def test_the_line_to_paste_for_a_value_under_an_mcp_prefix_passes_once_pasted():
    def register(sub, ctx):
        sub.add_parser("queue").add_argument("what", nargs="?", choices=("list", "done"))

    table = {"queue": READ}
    mod = types.SimpleNamespace(__name__="brain.commands.queue", register=register, DECLARE=table)
    line, = _read(mod)[1]
    assert '"queue done": {"kind": "write"}' in line
    table |= {"queue list": READ, "queue done": {"kind": "write"}}
    assert _read(mod)[1] == []


def test_a_table_that_disagrees_with_the_owners_gestures_is_listed():
    """brain.gestures is the one source: `queue apply` and `vault open` are the owner's whatever a table says."""
    queue = _registry.module_of("queue")
    mod = types.SimpleNamespace(__name__=queue.__name__, register=queue.register, DECLARE={
        **queue.DECLARE, "queue apply": {"kind": "write", "expose": "records"}, "queue order": {"kind": "owner"}})
    wrong = _read(mod)[1]
    assert "queue: 'queue apply' is the owner's in brain.gestures, declared write" in wrong
    assert "queue: 'queue order' is declared the owner's, and no gesture of brain.gestures says so" in wrong
    update = _registry.module_of("update")
    mod = types.SimpleNamespace(__name__=update.__name__, register=update.register,
                                DECLARE={"update": {"kind": "owner", "flags": {"--json": "read"}}})
    assert "update: 'update' with --json is the owner's in brain.gestures, declared read" in _read(mod)[1]


def test_every_command_is_listed_with_its_state_and_no_two_share_a_tool_name(monkeypatch):
    monkeypatch.setattr(plugins, "declared", lambda root: {})
    doc = _declare.document()
    rows = doc["leaves"]
    assert doc["v"] == 1 and len(rows) > 300
    names = Counter(_declare.tool_name(p) for p in rows if not p.startswith("memory_"))
    assert [n for n, c in names.items() if c > 1] == []
    # the eight tools of today, unchanged, each on its row
    assert {r["tool"] for r in rows.values() if r["state"] == "served"} == {t.name for t in mcpserver.TOOLS}
    assert rows["item show"]["tool"] == "brain_item_show" and rows["memory_propose"]["kind"] == "write"
    assert rows["queue"]["state"] == "ready" and rows["queue"]["toolset"] == "records"
    assert rows["queue add"]["state"] == "waits" and rows["queue add"]["toolset"] == "records-write"
    assert rows["queue done"]["reason"] == "the MCP guards refuse brain queue done"
    assert rows["queue apply"]["reason"] == "the owner's" and rows["ship"]["reason"] == "not declared"
    # a read that starts a project's own command is offered in its family, never in the default one; brain check only
    # does with --formats, which it hides
    assert [p for p, r in rows.items() if r["runs"] and r["toolset"] == "core"] == []
    assert rows["check"]["offers"] == ["--hygiene", "--project"] and rows["check"]["output"] == "text"
    assert "--write" not in rows["resume"]["offers"]   # it replaces the pack the next session reads
    assert rows["status"]["runs"] and rows["status"]["toolset"] == "machine"
    assert {frozenset(r) for r in rows.values()} == {frozenset(   # cli-leaves v1's keys
        ("module", "state", "tool", "kind", "flags", "toolset", "reason", "output", "long", "runs", "offers"))}
    assert set(_declare.KEYS) == set(rows["queue"]) and {r["state"] for r in rows.values()} == set(_declare.STATES)
    # a served tool says what it does before its module has a table
    assert all(r["kind"] and not r["reason"] for r in rows.values() if r["state"] == "served")
    assert rows["queue order"]["state"] == "closed"   # the owner's own order
    assert "--window" not in rows["usage quota"]["offers"]   # it would replace the week's forecast the gate reads


def test_a_projects_own_commands_are_listed_and_a_broken_plugin_breaks_nothing(monkeypatch, capsys):
    def update(sub, ctx):
        sub.add_parser("update")

    mods = {"a": _module({"fake": READ, "fake see": READ}), "b": lambda argv: 0,
            "d": types.SimpleNamespace(__name__="own", register=update, run=lambda a, r: 0, DECLARE={"update": READ})}
    monkeypatch.setattr(plugins, "declared", lambda root: {"lab": "a", "opaque": "b", "gone": "c", "own": "d"})
    monkeypatch.setattr(plugins, "resolve", lambda ref: print("loading") or mods[ref])
    rows = _declare.document()["leaves"]   # by default no project's code runs
    assert capsys.readouterr() == ("", "") and "lab fake see" not in rows
    assert rows["lab"]["state"] == "closed" and "--plugins" in rows["lab"]["reason"]
    rows = _declare.document(load=True)["leaves"]
    out = capsys.readouterr()
    assert out.out == "" and "loading" in out.err   # stdout is the document's
    assert rows["own update"]["state"] == "ready"   # `brain own update` is not `brain update`
    assert rows["lab fake see"]["state"] == "ready" and rows["lab fake see"]["tool"] == ""
    assert rows["opaque"]["reason"] == "a plugin with no parser to read"
    assert rows["gone"]["reason"] == "its plugin does not load: KeyError"


def test_the_command_prints_the_table_and_fails_on_a_wrong_one_only_where_files_are_read_strictly(monkeypatch, capsys):
    monkeypatch.setattr(plugins, "declared", lambda root: {})
    assert cli.main(["mcp", "tools", "--all", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["leaves"]["usage allow"]["kind"] == "owner"
    assert cli.main(["mcp", "tools", "--json"]) == 2 and "--json goes with --all" in capsys.readouterr().err
    monkeypatch.setitem(_registry.module_of("queue").DECLARE, "queue order", {"kind": "red"})
    assert cli.main(["mcp", "tools", "--all"]) == 1
    out = capsys.readouterr()
    assert "queue: 'queue order': kind 'red'" in out.err and " forms: 8 served, " in out.out
    monkeypatch.setenv("BRAIN_STRICT", "0")
    assert cli.main(["mcp", "tools", "--all"]) == 0


def test_the_lock_holds_the_declared_modules_alone():
    surface = dict(contracts.by_id()["cli-leaves"].row()["surface"])
    assert surface.pop("") == {"keys": list(_declare.KEYS), "states": list(_declare.STATES)}
    assert {k.split()[0] for k in surface} == {
        m.__name__.rsplit(".", 1)[1].replace("_", "-") for m in _registry.load() if hasattr(m, "DECLARE")}
    assert surface["queue"]["offers"] and surface["queue add"]["offers"] == []
