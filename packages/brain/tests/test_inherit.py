"""What a node of the scope tree hands down (brain.inherit, wi-brain-scope-inheritance; spec-brain-scope-resolver): the
table, the fold per merge, order and bad value, the chain, brain scope explain, the settings refused at v: 1. Fictitious
names only."""

import dataclasses
import json
import random
from pathlib import Path

import pytest

from brain import cli, config, governor, graph, inherit, paths, permissions, projects, schema, scopes
from brain.inherit import ABSENT, KEYS, Key, Layer, fold
from conftest import run_git

CAP = inherit.key_of("usage.sessions")
LEVEL = inherit.key_of("automation.levels.x")
TREE = """\
v: 2
scopes:
  pro: {type: sphere, title: Professional, usage: {sessions: 4}}
  acme: {type: company, title: ACME SA, parent: pro, classes: {floor: confidential}, usage: {sessions: 6}}
  finance: {type: unit, title: Finance, parent: acme}
"""
REGISTRY = """\
lab: {root: .}
ledger: {root: ../ledger, parent: finance, usage: {sessions: 2}}
ledger-ui: {root: ../ledger-ui, parent: ledger, usage: {sessions: 3}}
"""


def steps(e):
    return [(s.node, s.value, s.effect) for s in e.steps]


def at(*values, key=CAP, **last):
    """The fold of ``values`` on n0, n1...; ``last``: more of the last layer."""
    rows = [Layer(f"n{i}", "f", v) for i, v in enumerate(values)]
    rows[-1] = dataclasses.replace(rows[-1], **last)
    return fold(key, rows)


@pytest.fixture
def brain(tmp_path, monkeypatch, store):
    root = store.parent.parent
    for name in ("CLAUDE_BRAIN_DIR", "BRAIN_PERSONAL", "BRAIN_CONFIG", "BRAIN_PROJECTS", "BRAIN_SCOPES",
                 "BRAIN_PERMISSIONS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BRAIN_PERSONAL", str(root))
    (root / config.FILE).write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}, "engine": {"min": "v9.9.9"}}),
                                    encoding="utf-8")
    (root / projects.REGISTRY).write_text(REGISTRY, encoding="utf-8")
    (root / scopes.FILE).write_text(TREE, encoding="utf-8")
    return root


@pytest.fixture
def applied():
    """The table as the later slices leave it: every key of this item read along the chain."""
    return tuple(k if k.waits else dataclasses.replace(k, since=k.since or "9.9.9") for k in KEYS)


# --- the table ---

def test_every_key_of_config_json_has_a_nature():
    sections = {k for k, sub in config.entries() if isinstance(sub.get("properties"), dict)}
    silent = [k for k, _ in config.entries() if k not in sections and not inherit.nature(k)]
    assert silent == []   # a new config key: a Key of inherit.KEYS, or a pattern of inherit.OUTSIDE with its reason


def test_the_table_is_sound():
    names = [k.name for k in KEYS]
    assert len(names) == len(set(names))
    entries = [k for k, _ in config.entries()]
    for k in KEYS:
        assert k.merge in (inherit.TIGHTEN, inherit.FLOOR, inherit.NEAREST, inherit.STACK, inherit.UNION), k.name
        assert bool(k.order) == (k.merge in (inherit.TIGHTEN, inherit.FLOOR) or k.name == "never"), k.name
        assert k.name.split(".")[0] in {*inherit.NODE_SETTINGS, *scopes.NODE_KEYS}, k.name
        if k.root and "#" not in k.root:
            assert any(k.root == e or k.root.startswith(f"{e}.*") for e in entries), k.root
        assert k.name in inherit.SHAPES or k.name == "budgets", k.name
    for pattern in inherit.OUTSIDE:
        assert any(inherit.fnmatchcase(e, pattern) for e in entries), f"{pattern} matches no key"
    assert not inherit.NODE_SETTINGS & scopes.NODE_KEYS


def test_a_projects_own_keys_are_the_ones_its_readers_take():
    own = {k.name for k in KEYS if k.own and k.name.startswith("usage.")}
    assert own == {f"usage.{k}" for k in governor.LOWER_ONLY}


# --- the fold, one merge at a time ---

def test_a_cap_takes_the_smallest_and_says_why_not_the_others():
    e = at(8, 4, 4, 6, 2)
    assert e.value == 2
    assert [s.effect for s in e.steps] == ["set", "tightened", "same", "ignored", "tightened"]
    assert "above 4" in e.steps[3].why


def test_the_brains_own_file_replaces_the_engines_default():
    e = fold(CAP, [Layer(inherit.ENGINE, "g", 8), Layer("global", "config.json", 10, root=True), Layer("a", "f", 12)])
    assert e.value == 10 and steps(e) == [("engine", 8, "default"), ("global", 10, "set"), ("a", 12, "ignored")]
    assert e.source.node == "global"


@pytest.mark.parametrize("values, want", [(("auto", "ask", "auto"), "ask"), (("ask", "manual"), "manual"),
                                          (("manual", "auto"), "manual")])
def test_a_level_only_goes_down(values, want):
    assert at(*values, key=LEVEL).value == want


def test_a_class_floor_only_rises():
    key = inherit.key_of("classes.floor")
    e = at("private", "confidential", "private", key=key)
    assert e.value == "confidential" and e.steps[-1].effect == "ignored"


def test_sets_of_bans_grow_and_sets_of_permissions_shrink():
    bans, allowed = inherit.key_of("capabilities.forbid"), inherit.key_of("providers")
    assert at(["a"], ["b", "a"], key=bans).value == ["a", "b"]
    e = at(["a", "b"], ["b", "c"], key=allowed)
    assert e.value == ["b"] and e.steps[-1].effect == "tightened"
    assert at(["b"], ["b", "c"], key=allowed).steps[-1].effect == "ignored"
    assert at(["b"], [], key=allowed).value == []   # an empty list is a value


def test_what_is_left_of_a_budget_is_the_smallest():
    assert at(50, 80, 30, key=inherit.key_of("budgets")).value == 30


def test_a_preference_takes_the_nearest_and_an_empty_text_is_a_value():
    key = inherit.key_of("notify.quiet_hours")
    e = at("20:00-08:00", "", key=key)
    assert e.value == "" and e.steps[-1].effect == "replaced"
    assert at("20:00-08:00", ABSENT, key=key).value == "20:00-08:00"


def test_a_lock_holds_what_is_above_it_and_the_highest_wins():
    key = inherit.key_of("brief.classes.trivial.model")
    e = fold(key, [Layer("a", "f", "haiku", lock=True), Layer("b", "f", "opus", lock=True), Layer("c", "f", "sonnet")])
    assert e.value == "haiku" and [s.effect for s in e.steps] == ["set", "locked", "locked"]
    assert e.steps[-1].why == "a locks it"
    assert fold(CAP, [Layer("a", "f", 4, lock=True), Layer("b", "f", 2)]).value == 2   # a guard is never locked


def test_channels_add_up_and_a_name_given_twice_is_not_read():
    key = inherit.key_of("notify.channels")
    e = at({"mail": {"type": "email"}}, {"mail": {"type": "ntfy"}, "push": {"type": "ntfy"}}, key=key)
    assert e.value == {"mail": {"type": "email"}, "push": {"type": "ntfy"}}
    assert e.steps[-1].effect == "added" and "'mail'" in e.problems[0]
    assert e.as_dict()["value"] == {"count": 2}   # a channel holds addresses: never printed


def test_a_list_stacks_root_first():
    e = fold(Key("rules", inherit.STACK), [Layer("a", "f", ["one"]), Layer("b", "f", ["two"])])
    assert e.value == ["one", "two"] and e.steps[-1].effect == "added"


def test_never_adds_to_a_category_and_takes_nothing_away():
    key = inherit.key_of("never")
    top = {"money": {"why": ["ours"], "find": ["pay"], "deny": ["Shell(pay *)"]}}
    low = {"money": {"why": ["theirs"], "deny": ["Shell(wire *)"]}, "remote": {"find": ["x"]},
           "remote-2": {"find": ["y"], "deny": ["Shell(y)"]}}
    e = at(top, low, key=key)
    assert e.value["money"]["deny"] == ["Shell(pay *)", "Shell(wire *)"]
    assert e.value["money"]["why"] == ["ours", "theirs"]
    assert "remote" not in e.value and "remote-2" in e.value and "no deny" in e.problems[0]
    assert top["money"]["deny"] == ["Shell(pay *)"]   # the layer itself is left as it was


def test_a_value_it_cannot_read_is_passed_over_or_closes():
    e = at(4, "many", fault="a whole number")
    assert e.value == 4 and e.steps[-1].effect == "invalid" and e.problems
    e = at("auto", "sometimes", key=LEVEL, fault="no level")
    assert e.value == "manual" and "read as manual" in e.steps[-1].why


def test_on_random_chains_a_lower_node_is_never_looser():
    rng = random.Random(7)
    orders = {"usage.sessions": (lambda r: r.randint(0, 9), lambda a, b: a <= b),
              "automation.levels.x": (lambda r: r.choice(("manual", "ask", "auto")),
                                      lambda a, b: inherit.ranks(LEVEL).index(a) <= inherit.ranks(LEVEL).index(b)),
              "capabilities.forbid": (lambda r: r.sample("abcd", r.randint(0, 3)), lambda a, b: set(a) >= set(b)),
              "providers": (lambda r: r.sample("abcd", r.randint(0, 4)), lambda a, b: set(a) <= set(b))}
    for name, (draw, tighter) in orders.items():
        for _ in range(100):
            values = [draw(rng) for _ in range(rng.randint(2, 6))]
            key = inherit.key_of(name)
            assert tighter(at(*values, key=key).value, at(*values[:-1], key=key).value), (name, values)


# --- the files ---

def test_the_specs_example_folds_as_written(brain, applied):
    e = inherit.effective("usage.sessions", "ledger-ui", inherit.source(brain), applied)
    doc = e.as_dict()
    assert (doc["value"], doc["merge"], doc["order"], doc["stale"], doc["problems"]) == (2, "tighten", "min", None, [])
    assert doc["steps"] == [
        {"node": "engine", "where": "governor.DEFAULTS", "value": 8, "effect": "default"},
        {"node": "pro", "where": "scopes.yaml", "value": 4, "effect": "tightened"},
        {"node": "acme", "where": "scopes.yaml", "value": 6, "effect": "ignored", "why": "above 4: a guard only tightens"},
        {"node": "ledger", "where": "projects.yaml", "value": 2, "effect": "tightened"},
        {"node": "ledger-ui", "where": "projects.yaml", "value": 3, "effect": "ignored",
         "why": "above 2: a guard only tightens"}]


def governed(brain):
    return governor.settings(str(brain))


def test_a_groups_cap_holds_for_every_project_under_it(brain):
    """The governor and the explanation give one answer, at both versions of the file."""
    for v, want in (("v: 2", {"lab": 8, "ledger": 2, "ledger-ui": 2}), ("v: 1", {"lab": 8, "ledger": 2, "ledger-ui": 3})):
        (brain / scopes.FILE).write_text(TREE.replace("v: 2", v), encoding="utf-8")
        src, st = inherit.source(brain), governed(brain)
        assert {p: governor.caps(st, p)["sessions"] for p in want} == want, v
        for p in want:
            for cap in governor.LOWER_ONLY:
                assert inherit.effective(f"usage.{cap}", p, src).value == governor.caps(st, p)[cap], (v, p, cap)


def test_a_cap_says_whose_it_is(brain):
    (brain / projects.REGISTRY).write_text("lab: {root: .}\nledger: {root: ../ledger, parent: finance}\n", encoding="utf-8")
    st = governed(brain)
    assert governor.caps(st, "ledger")["sessions"] == 4 and governor.cap_from(st, "ledger", "sessions") == "pro"
    assert governor.cap_from(st, "lab", "sessions") == "" == governor.cap_from(st, "ledger", "brainstorms")


def test_a_group_lowers_the_quota_thresholds_too(brain):
    (brain / scopes.FILE).write_text(TREE.replace("{sessions: 4}", "{warn: 60, critical: 70.5}"), encoding="utf-8")
    lim = governor.caps(governed(brain), "ledger")
    assert (lim["warn"], lim["critical"]) == (60, 70.5)
    assert governor.caps(governed(brain), "lab")["warn"] == 80.0


def test_an_edit_of_the_tree_moves_the_next_answer(brain):
    assert governor.caps(governed(brain), "ledger-ui")["sessions"] == 2
    (brain / scopes.FILE).write_text(TREE.replace("sessions: 4", "sessions: 1"), encoding="utf-8")
    assert governor.caps(governed(brain), "ledger-ui")["sessions"] == 1


def test_an_edit_of_a_tree_config_json_names_moves_it_too(brain):
    (brain / "trees").mkdir()
    (brain / scopes.FILE).rename(brain / "trees" / "t.yaml")
    (brain / config.FILE).write_text(json.dumps({"v": 1, "scopes": "trees/t.yaml"}), encoding="utf-8")
    assert governor.caps(governed(brain), "ledger-ui")["sessions"] == 2
    (brain / "trees" / "t.yaml").write_text(TREE.replace("sessions: 4", "sessions: 1"), encoding="utf-8")
    assert governor.caps(governed(brain), "ledger-ui")["sessions"] == 1


@pytest.mark.parametrize("name", [projects.REGISTRY, scopes.FILE])
def test_a_broken_file_keeps_the_last_caps_read(brain, name):
    (brain / projects.REGISTRY).write_text(REGISTRY.replace(", usage: {sessions: 2}", ""), encoding="utf-8")
    assert governor.caps(governed(brain), "ledger")["sessions"] == 4
    good = (brain / name).read_text(encoding="utf-8")
    for broken in ("a: [", "b: {"):   # twice: the second failure still has the first good read
        (brain / name).write_text(broken, encoding="utf-8")
        st = governed(brain)
        assert governor.caps(st, "ledger")["sessions"] == 4, broken
        assert any("last caps" in e for e in st["errors"])
    (brain / name).write_text(good.replace("sessions: 4", "sessions: 5"), encoding="utf-8")
    assert governor.caps(governed(brain), "ledger")["sessions"] == (5 if name == scopes.FILE else 4)
    assert not governed(brain)["errors"]


def test_a_chain_that_stops_keeps_the_last_caps_read(brain):
    (brain / projects.REGISTRY).write_text(REGISTRY.replace(", usage: {sessions: 2}", ""), encoding="utf-8")
    assert governor.caps(governed(brain), "ledger")["sessions"] == 4
    (brain / scopes.FILE).write_text("v: 2\nscopes:\n  other: {type: unit}\n", encoding="utf-8")
    st = governed(brain)
    assert governor.caps(st, "ledger")["sessions"] == 4 and any("'finance'" in e for e in st["errors"])


def test_a_worktree_kept_elsewhere_takes_its_projects_caps(brain, tmp_path):
    ledger = tmp_path / "ledger"
    (ledger / "sub").mkdir(parents=True)
    (ledger / "sub" / "a.txt").write_text("a", encoding="utf-8")
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "x")):
        run_git(ledger, *args)
    away = tmp_path / "scratch" / "wt"
    run_git(ledger, "worktree", "add", "-q", str(away))
    st = governed(brain)
    assert governor.project_of(str(away), st) == ""
    assert governor.project_here(str(away), st) == "ledger" == governor.project_here(str(away / "sub"), st)
    assert governor.project_here(str(tmp_path), st) == ""


def test_the_folder_acted_on_does_not_choose_the_caps(brain, tmp_path, monkeypatch):
    """INH-3: a project that is a brain of its own takes the personal brain's caps, from its root as from below."""
    (brain / config.FILE).write_text(json.dumps({"v": 1, "usage": {"guard": {"sessions": 10}}}), encoding="utf-8")
    monkeypatch.delenv("BRAIN_PERSONAL")
    monkeypatch.setenv("BRAIN_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir(exist_ok=True)
    paths.personal_file().write_text(json.dumps({"root": str(brain)}), encoding="utf-8")
    own = tmp_path / "garden"
    (own / "src").mkdir(parents=True)
    (own / config.FILE).write_text(json.dumps({"v": 1, "usage": {"guard": {"sessions": 99}}}), encoding="utf-8")
    assert [governor.settings(str(d))["limits"]["sessions"] for d in (own, own / "src", brain)] == [10, 10, 10]
    paths.personal_file().unlink()
    assert governor.settings(str(own))["limits"]["sessions"] == 99   # no personal brain: the folder's own


def test_a_config_named_by_the_environment_only_lowers_a_cap(brain, tmp_path, monkeypatch):
    other = tmp_path / "other.json"
    monkeypatch.setenv("BRAIN_CONFIG", str(other))
    monkeypatch.setenv("BRAIN_PROJECTS", str(brain / projects.REGISTRY))
    monkeypatch.setenv("BRAIN_SCOPES", str(brain / scopes.FILE))
    for asked, want in ((50, 8), (3, 3)):
        other.write_text(json.dumps({"v": 1, "usage": {"guard": {"sessions": asked}}}), encoding="utf-8")
        assert governed(brain)["limits"]["sessions"] == want
        assert inherit.effective("usage.sessions", "lab", inherit.source(brain)).value == want


def test_a_config_named_by_the_environment_alone_moves_nothing_else(brain, tmp_path, monkeypatch):
    """Its folder's registry and tree are not read, nor its other settings; a cap it does not hold stays the brain's."""
    (brain / config.FILE).write_text(json.dumps({"v": 1, "usage": {"guard": {"brainstorms": 3}}}), encoding="utf-8")
    monkeypatch.delenv("BRAIN_PERSONAL")
    monkeypatch.setenv("BRAIN_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir(exist_ok=True)
    paths.personal_file().write_text(json.dumps({"root": str(brain)}), encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    (other / config.FILE).write_text(json.dumps({"v": 1, "usage": {"guard": {
        "enabled": False, "memory": 100, "sessions": 50, "warn": 70}}}), encoding="utf-8")
    (other / projects.REGISTRY).write_text("ledger: {root: ../ledger}\n", encoding="utf-8")
    (other / scopes.FILE).write_text("v: 2\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(other / config.FILE))
    st = governor.settings(str(tmp_path))
    assert st["errors"] == [] and st["limits"] == {**governor.DEFAULTS, "brainstorms": 3, "warn": 70}
    assert governor.caps(st, "ledger")["sessions"] == 2 and governor.caps(st, "ledger-ui")["sessions"] == 2
    src = inherit.source(tmp_path)
    for cap in governor.LOWER_ONLY:
        assert inherit.effective(f"usage.{cap}", "ledger-ui", src).value == governor.caps(st, "ledger-ui")[cap], cap


PLAIN = REGISTRY.replace(", usage: {sessions: 2}", "")   # ledger has no cap of its own: pro's holds


def kept_when(brain, name, broken, want, said):
    """``name`` made ``broken`` twice over: the caps {project: N} that hold, and the error line."""
    for text in (broken, broken + " "):   # the second failure still has the first good read
        (brain / name).write_text(text, encoding="utf-8")
        st = governed(brain)
        assert {p: governor.caps(st, p)["sessions"] for p in want} == want, text
        assert any(said in e and "UTC)" in e for e in st["errors"]), st["errors"]
        assert len(st["errors"]) == len(set(st["errors"]))


@pytest.mark.parametrize("old, new, said", [
    ("sessions: 4", "sessions: many", "scope pro: usage.sessions: a whole number of 0 or more"),
    ("{sessions: 4}", "4", "scope pro: usage is a mapping of"),
    ("{sessions: 4}", "", "scope pro: usage: is empty"),
    ("v: 2", "v: two", "v: 'two' is not one this engine reads"),
    ("v: 2", "v: 3", "v: 3 is not one this engine reads")])
def test_a_groups_value_that_cannot_be_read_keeps_the_last_cap(brain, old, new, said):
    (brain / projects.REGISTRY).write_text(PLAIN, encoding="utf-8")
    assert governor.caps(governed(brain), "ledger")["sessions"] == 4
    kept_when(brain, scopes.FILE, TREE.replace(old, new), {"ledger": 4, "lab": 8}, said)
    (brain / scopes.FILE).write_text(TREE.replace("sessions: 4", "sessions: 5"), encoding="utf-8")
    st = governed(brain)
    assert governor.caps(st, "ledger")["sessions"] == 5 and st["errors"] == []


@pytest.mark.parametrize("name, broken, said", [
    (projects.REGISTRY, "", "missing or empty"), (projects.REGISTRY, "- a", "not a mapping"),
    (scopes.FILE, "", "missing or empty"), (config.FILE, "{", "not readable JSON"),
    (projects.REGISTRY, PLAIN.replace("parent: finance", "parent: [finance]"), "not a node's id")])
def test_a_file_that_says_nothing_keeps_the_last_limits(brain, name, broken, said):
    (brain / config.FILE).write_text(json.dumps({"v": 1, "usage": {"guard": {"sessions": 6}}}), encoding="utf-8")
    (brain / projects.REGISTRY).write_text(PLAIN, encoding="utf-8")
    assert governor.caps(governed(brain), "lab")["sessions"] == 6
    kept_when(brain, name, broken, {"ledger": 4, "lab": 6}, said)
    (brain / name).unlink()
    assert governor.caps(governed(brain), "ledger")["sessions"] == 4


def test_what_is_taken_back_in_a_file_that_reads_is_not_kept(brain):
    assert governor.caps(governed(brain), "ledger")["sessions"] == 2
    (brain / projects.REGISTRY).write_text("{}", encoding="utf-8")
    assert governed(brain)["projects"] == {} and governed(brain)["errors"] == []
    (brain / projects.REGISTRY).write_text(PLAIN, encoding="utf-8")
    assert governor.caps(governed(brain), "ledger")["sessions"] == 4
    (brain / scopes.FILE).write_text("v: 1\n", encoding="utf-8")   # the way back
    st = governed(brain)
    assert governor.caps(st, "ledger")["sessions"] == 8 and st["errors"] == []


@pytest.mark.parametrize("v", [1, 2])
def test_a_chain_that_stops_never_holds_a_projects_own_cap(brain, v):
    """Its parent names no node: at v: 1, as with no tree, nothing comes from above; its own cap is read either way."""
    (brain / scopes.FILE).write_text(f"v: {v}\n", encoding="utf-8")
    for own, want in (("{sessions: 2}", 2), ("{sessions: 5}", 5), ("{}", 8)):
        (brain / projects.REGISTRY).write_text(f"lab: {{root: .}}\nledger: {{root: ../ledger, parent: gone, usage: {own}}}\n",
                                               encoding="utf-8")
        st = governed(brain)
        assert governor.caps(st, "ledger")["sessions"] == want
        assert [("'gone'" in e) for e in st["errors"]] == ([True] if v == 2 else [])


def test_a_projects_own_cap_that_cannot_be_read_keeps_the_last(brain):
    assert governor.caps(governed(brain), "ledger")["sessions"] == 2
    kept_when(brain, projects.REGISTRY, REGISTRY.replace("sessions: 2", "sessions: two"), {"ledger": 2, "ledger-ui": 2},
              "project ledger: usage.sessions")


def test_the_last_caps_are_one_brains_own(brain, tmp_path, monkeypatch):
    assert governor.caps(governed(brain), "ledger")["sessions"] == 2
    other = tmp_path / "other"
    other.mkdir()
    (other / config.FILE).write_text('{"v": 1}', encoding="utf-8")
    (other / projects.REGISTRY).write_text("ledger: [", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PERSONAL", str(other))
    st = governor.settings(str(other))
    assert st["projects"] == {} and len(st["errors"]) == 1 and "hold" not in st["errors"][0]


def test_the_explanation_says_which_cap_the_guard_still_holds(brain):
    (brain / projects.REGISTRY).write_text(PLAIN, encoding="utf-8")
    governed(brain)
    (brain / scopes.FILE).write_text("v: [", encoding="utf-8")
    e = inherit.effective("usage.sessions", "ledger", inherit.source(brain))
    assert e.value == 8 and any("the usage guard holds 4, of pro" in n for n in e.notes)
    assert not any("holds" in n for n in inherit.effective("usage.warn", "ledger", inherit.source(brain)).notes)


def started(monkeypatch, cwd, running=0, brainstorms=0, pct=10, title="t"):
    """The hook's answer to a session started from ``cwd``: (its decision, its words), ("", "") when it lets it go."""
    monkeypatch.setattr(governor, "sessions_now", lambda now, lim: {
        "running": running, "headless": 0, "brainstorms": brainstorms, "source": "app", "brainstorm_titles": []})
    at = governor._iso(governor._now())
    monkeypatch.setattr(governor, "quota_now", lambda now, lim: {
        "windows": {"5h": {"pct": pct, "at": at, "resets": at, "how": "read"}}, "newest": at, "opted_in": True,
        "usd_per_pct": None})
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 50.0, "available_gb": 24.0})
    out = governor.decide({"tool_name": "mcp__x__start_session", "cwd": str(cwd), "session_id": "s",
                           "tool_input": {"title": title}})
    hook = (out or {}).get("hookSpecificOutput", {})
    return hook.get("permissionDecision", ""), hook.get("permissionDecisionReason", "")


@pytest.mark.parametrize("usage, seen, decision, said", [
    ("sessions: 3", {"running": 3}, "deny", "usage.sessions 3 of pro"),
    ("brainstorms: 1", {"brainstorms": 1, "title": "Brainstorm: x"}, "deny", "the cap is 1 for ledger, usage.brainstorms of pro"),
    ("critical: 60", {"pct": 61}, "deny", "CRITICAL from 60 % of pro"),
    ("warn: 40", {"pct": 41}, "ask", "WARN from 40 % of pro, CRITICAL from 95 %)")])
def test_a_refusal_names_the_group_that_set_the_cap(brain, monkeypatch, usage, seen, decision, said):
    (brain / projects.REGISTRY).write_text(PLAIN, encoding="utf-8")
    (brain / scopes.FILE).write_text(TREE.replace("sessions: 4", usage), encoding="utf-8")
    got = started(monkeypatch, brain.parent / "ledger", **seen)
    assert got[0] == decision and said in got[1]
    assert started(monkeypatch, brain, **seen) == ("", "")   # lab is not under pro


def test_the_hook_reads_a_worktree_as_its_project(brain, tmp_path, monkeypatch):
    """Kept in another project's folder too; a worktree of the brain itself never brings its own, looser files."""
    ledger, inside = tmp_path / "ledger", brain / "wt"
    ledger.mkdir()
    (ledger / "a").write_text("a", encoding="utf-8")
    for repo in (ledger, brain):
        for args in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "x")):
            run_git(repo, *args)
    run_git(ledger, "worktree", "add", "-q", str(inside))
    run_git(ledger, "worktree", "add", "-q", str(tmp_path / "away"))
    for d in (inside, tmp_path / "away"):
        decision, why = started(monkeypatch, d, running=2)
        assert decision == "deny" and "usage.sessions 2 of ledger" in why, d
    monkeypatch.delenv("BRAIN_PERSONAL")
    monkeypatch.setenv("BRAIN_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir(exist_ok=True)
    paths.personal_file().write_text(json.dumps({"root": str(brain)}), encoding="utf-8")
    copy = tmp_path / "copy"
    run_git(brain, "worktree", "add", "-q", str(copy))
    (copy / config.FILE).write_text(json.dumps({"v": 1, "usage": {"guard": {"sessions": 50}}}), encoding="utf-8")
    assert "usage.guard.sessions 8" in started(monkeypatch, copy, running=8)[1]


def test_a_worktree_registered_as_a_project_is_itself(tmp_path):
    main, tree = tmp_path / "main", tmp_path / "tree"
    main.mkdir()
    (main / "a").write_text("a", encoding="utf-8")
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "x"), ("worktree", "add", "-q", str(tree))):
        run_git(main, *args)
    roots = [(projects._norm(main), "main"), (projects._norm(tree), "tree")]
    assert [governor.place(d, roots) for d in (main, tree, tmp_path)] == ["main", "tree", ""]
    assert governor.place(tree, roots[:1]) == "main"


def test_at_v1_nothing_but_the_floor_and_the_facets_goes_down(brain, applied):
    (brain / scopes.FILE).write_text(TREE.replace("v: 2", "v: 1"), encoding="utf-8")
    src = inherit.source(brain)
    e = inherit.effective("usage.sessions", "ledger-ui", src, applied)
    assert e.value == 3 and "before scopes.yaml v: 2" in e.steps[1].why
    tree = scopes.load(brain)
    floor = inherit.effective("classes.floor", "ledger-ui", src)
    assert (floor.value, floor.source.node) == scopes.floor(tree, "ledger-ui") == ("confidential", "acme")


def test_a_chain_follows_an_alias_and_says_where_it_stops(brain, applied):
    text = TREE.replace("  finance: {type: unit, title: Finance, parent: acme}",
                        "  money: {type: unit, title: Finance, parent: acme, aliases: [finance]}")
    (brain / scopes.FILE).write_text(text, encoding="utf-8")
    src = inherit.source(brain)
    assert inherit.chain(src, "ledger-ui") == (["pro", "acme", "money", "ledger"], "")
    (brain / scopes.FILE).write_text(text.replace(", aliases: [finance]", ""), encoding="utf-8")
    src = inherit.source(brain)
    up, why = inherit.chain(src, "ledger-ui")
    assert up == ["ledger"] and "'finance'" in why
    assert "not read" in inherit.effective("usage.sessions", "ledger-ui", src, applied).stale
    level = inherit.effective("automation.levels.engine-clone-pull", "ledger-ui", src, applied)
    assert level.value == "manual"   # a level it cannot be sure of closes


def test_a_loop_and_an_id_declared_twice_end_the_chain(brain):
    (brain / scopes.FILE).write_text("v: 2\nscopes:\n  a: {type: unit, parent: b}\n  b: {type: unit, parent: a}\n"
                                     "  ledger: {type: unit}\n", encoding="utf-8")
    src = inherit.source(brain)
    assert "loop" in inherit.chain(src, "a")[1]
    assert "declared twice" in inherit.chain(src, "ledger-ui")[1]


def test_a_node_locks_a_preference_below_it(brain, applied):
    (brain / scopes.FILE).write_text(
        "v: 2\nscopes:\n  finance: {type: unit, lock: [brief.classes.trivial], "
        "brief: {classes: {trivial: {model: small}}}}\n", encoding="utf-8")
    (brain / projects.REGISTRY).write_text(
        REGISTRY.replace("usage: {sessions: 2}", "brief: {classes: {trivial: {model: big, effort: high}}}"),
        encoding="utf-8")
    src = inherit.source(brain)
    assert inherit.effective("brief.classes.trivial.model", "ledger", src, applied).value == "small"
    assert inherit.effective("brief.classes.trivial.effort", "ledger", src, applied).value == "low"   # locked with it
    assert "brief.classes.trivial.model" in inherit.names(src, "ledger", applied)


def test_permissions_yaml_is_the_brains_own_never(brain):
    (brain / permissions.FILE).write_text("v: 1\nnever: {remote: {find: 'git remote'}}\n", encoding="utf-8")
    e = inherit.effective("never", "lab", inherit.source(brain))
    assert set(e.value) == {c.name for c in permissions.categories({"never": {"remote": {"find": "x"}}})[0]}


def test_a_level_above_its_ceiling_reads_manual_as_brain_automation_does(brain):
    from brain import automation
    cfg = {"v": 1, "automation": {"levels": {"money": "auto", "session-archive": "ask", "usage-allow": "often"}}}
    (brain / config.FILE).write_text(json.dumps(cfg), encoding="utf-8")
    src = inherit.source(brain)
    want = automation.resolve()
    for gesture in cfg["automation"]["levels"]:
        assert inherit.effective(f"automation.levels.{gesture}", "lab", src).value == want[gesture].level, gesture


def test_the_personal_brain_holds_in_a_project_with_a_config_of_its_own(brain, tmp_path, monkeypatch):
    """INH-3: the folder acted on does not decide whose settings count, with $BRAIN_PERSONAL or the machine's pointer."""
    (brain / config.FILE).write_text(json.dumps({"v": 1, "usage": {"guard": {"sessions": 11}}}), encoding="utf-8")
    other = tmp_path / "ledger"
    other.mkdir()
    (other / config.FILE).write_text(json.dumps({"v": 1}), encoding="utf-8")
    assert paths.brain_dir(other) == brain
    monkeypatch.delenv("BRAIN_PERSONAL")
    monkeypatch.setenv("BRAIN_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir(exist_ok=True)
    paths.personal_file().write_text(json.dumps({"root": str(brain)}), encoding="utf-8")
    assert paths.brain_dir(other) == brain
    e = inherit.effective("usage.sessions", "lab", inherit.source(other))
    assert e.value == 11
    assert any("of its own" in n for n in inherit.effective("brief.ceiling", "ledger", inherit.source(other)).notes)
    paths.personal_file().unlink()
    assert paths.brain_dir(other) == other   # no personal brain named: the folder's own


@pytest.mark.parametrize("named", ["variable", "pointer"])
def test_another_checkout_of_the_brain_answers_as_every_other_command(brain, tmp_path, monkeypatch, named):
    """A worktree is read for itself, but where a variable names the brain: config, registry and tree alike."""
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "x")):
        run_git(brain, *args)
    tree = tmp_path / "tree"
    run_git(brain, "worktree", "add", "-q", str(tree))
    (tree / config.FILE).write_text(json.dumps({"v": 1, "usage": {"guard": {"sessions": 3}}}), encoding="utf-8")
    (tree / scopes.FILE).write_text(TREE.replace("floor: confidential", "floor: secret"), encoding="utf-8")
    (tree / projects.REGISTRY).write_text(REGISTRY + "extra: {root: ../extra}\n", encoding="utf-8")
    if named == "pointer":
        monkeypatch.delenv("BRAIN_PERSONAL")
        monkeypatch.setenv("BRAIN_HOME", str(tmp_path / "home"))
        (tmp_path / "home").mkdir(exist_ok=True)
        paths.personal_file().write_text(json.dumps({"root": str(brain)}), encoding="utf-8")
    itself = named == "pointer"
    src = inherit.source(tree)
    assert src.base == (tree if itself else brain) and inherit.source(brain).base == brain
    assert inherit.effective("usage.sessions", "lab", src).value == (3 if itself else 8) == \
        config.load(tree).data.get("usage", {}).get("guard", {}).get("sessions", 8)
    assert inherit.effective("classes.floor", "finance", src).value == ("secret" if itself else "confidential")
    assert ("extra" in src.tree.nodes) == itself == ("extra" in projects.raw(tree))


# --- the explanation and the readers of today give one answer ---

def test_the_floor_and_the_facets_are_the_ones_their_readers_give(brain):
    """On trees of any shape, those brain check refuses included: what is explained is what is applied."""
    rng = random.Random(3)
    for _ in range(60):
        names = ["a", "b", "c", "d"]
        box = {n: {"type": "unit", "parent": rng.choice([*names, "b-old", "nowhere", "global", "p"])} for n in names}
        box["b"]["aliases"] = ["b-old"]
        reg = {"lab": {"root": "."}, "p": {"root": "../p", "parent": rng.choice([*names, "b-old"])},
               "gone": {"status": "archived", "parent": "a"}, "far": {"access": "read", "parent": "b"},
               "client": {"tenant": {"root": "x"}, "parent": "c"}}
        if rng.random() < .3:
            box["p"] = {"type": "unit"}
        for spec in (*box.values(), *reg.values()):
            if rng.random() < .5:
                spec["classes"] = {"floor": rng.choice(["private", "confidential", "secret"])}
            if rng.random() < .5:
                spec["perimeter"] = rng.choice(["life", "enterprise"])
        (brain / scopes.FILE).write_text(json.dumps({"v": 1, "scopes": box}), encoding="utf-8")
        (brain / projects.REGISTRY).write_text(json.dumps(reg), encoding="utf-8")
        src = inherit.source(brain)
        for nid in src.tree.nodes:
            e = inherit.effective("classes.floor", nid, src)
            assert (e.value or "", e.source.node if e.source else "") == scopes.floor(src.tree, nid), (nid, box)
            assert inherit.effective("perimeter", nid, src).value == scopes.facet(src.tree, nid, "perimeter")[0], (nid, box)


def test_the_class_floor_has_one_reader(brain, monkeypatch, capsys):
    """Whatever brain.scopes.floor answers is the value and the source given, a level of the steps or not."""
    for answer in (("secret", "pro"), ("confidential", "acme"), ("secret", "")):
        monkeypatch.setattr(scopes, "floor", lambda tree, nid, answer=answer: answer)
        e = inherit.effective("classes.floor", "ledger", inherit.source(brain))
        assert (e.value, e.source.node) == (answer[0], answer[1] or "ledger") and e.as_dict()["value"] == answer[0]
    monkeypatch.setattr(scopes, "floor", lambda tree, nid: ("", ""))
    assert inherit.effective("classes.floor", "ledger", inherit.source(brain)).value is None


def test_a_node_that_carries_no_facet_says_so(brain):
    (brain / scopes.FILE).write_text("v: 1\nscopes:\n  a: {type: unit, perimeter: enterprise}\n", encoding="utf-8")
    (brain / projects.REGISTRY).write_text("lab: {root: .}\ngone: {status: archived, parent: a}\n", encoding="utf-8")
    e = inherit.effective("perimeter", "gone", inherit.source(brain))
    assert e.value is None and any("carries no perimeter" in n for n in e.notes)


@pytest.mark.parametrize("data", [
    {"v": 1, "automation": {"v": 2, "levels": {}}}, {"v": 1, "automation": {"v": "1"}},
    {"v": 1, "automation": {"levels": []}}, {"v": 1, "automation": "oops"}, {"v": 99},
    {"v": 1, "automation": {"levels": {"engine-clone-pull": None}}}, {"v": 1, "automation": {"levels": {}}}, {"v": 1},
    {"v": 1, "automation": {"levels": {"engine-clone-pull": "ask"}}}, None])
@pytest.mark.parametrize("where", ["brain", "named", "anchor"])
def test_a_level_is_the_one_brain_automation_reads(brain, tmp_path, monkeypatch, data, where):
    """Whatever the shape of the section, in the brain's file, in the one $BRAIN_CONFIG names, or in the one it hides."""
    from brain import automation
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"v": 1}), encoding="utf-8")
    f = other if where == "named" else brain / config.FILE
    f.write_text("{" if data is None else json.dumps(data), encoding="utf-8")
    if where != "brain":
        monkeypatch.setenv("BRAIN_CONFIG", str(other))
    monkeypatch.chdir(brain)
    e = inherit.effective("automation.levels.engine-clone-pull", "lab", inherit.source(brain))
    want = automation.one("engine-clone-pull")
    assert e.value == want.level and bool(e.problems) == ("cannot be read" in " ".join(want.steps)
                                                          or "no level" in " ".join(want.steps)), (e, want)


def test_a_level_of_no_gesture_this_engine_knows_is_manual(brain):
    from brain import automation
    (brain / config.FILE).write_text(json.dumps({"v": 1, "automation": {"levels": {"no-such-gesture": "auto"}}}),
                                     encoding="utf-8")
    for gesture in ("no-such-gesture", "never-written"):
        e = inherit.effective(f"automation.levels.{gesture}", "lab", inherit.source(brain))
        assert e.value == automation.one(gesture).level == "manual" and "no gesture" in e.steps[-1].why


def test_a_level_closed_by_a_bad_value_says_which_file_closed_it(brain, capsys):
    (brain / config.FILE).write_text(json.dumps({"v": 1, "automation": {"levels": {"engine-clone-pull": "often"}}}),
                                     encoding="utf-8")
    e = inherit.effective("automation.levels.engine-clone-pull", "lab", inherit.source(brain))
    assert e.value == "manual" and (e.source.node, e.source.where) == ("global", config.FILE)
    assert cli.main(["scope", "explain", "--scope", "lab"]) == 0
    row = next(x for x in capsys.readouterr().out.splitlines() if "engine-clone-pull" in x)
    assert "manual" in row and "config.json" in row


def test_one_bad_category_of_never_leaves_the_others(brain):
    never = {"remote": {"find": "git remote"}, "bad": {"find": "x", "wat": 1}, "new": {"deny": ["Bash(x)"]},
             "other": {"find": "(", "deny": ["Bash(y)"]}, "money": {"find": "(", "deny": ["Bash(z)"], "probes": "no"}}
    (brain / permissions.FILE).write_text(json.dumps({"v": 1, "never": never}), encoding="utf-8")
    cats, errors = permissions.categories({"never": never})
    e = inherit.effective("never", "lab", inherit.source(brain))
    assert set(e.value) == {c.name for c in cats} and "remote" in e.value and len(e.problems) == len(errors)
    for c in cats:
        assert e.value[c.name]["find"] == [p.pattern for p in c.find.pats], c.name


def test_a_channel_is_every_projects(brain):
    from brain import notify
    (brain / projects.REGISTRY).write_text(json.dumps({
        "lab": {"root": ".", "notify": {"channels": {"push": {"type": "ntfy", "topic_env": "T"}}}},
        "ledger": {"root": "../ledger", "parent": "lab", "notify": {"levels": {"critical": ["push"]}}}}), encoding="utf-8")
    e = inherit.effective("notify.channels", "ledger", inherit.source(brain))
    assert "push" in notify.config(projects.load(brain)["ledger"], projects.load(brain)).channels
    assert any("already route to a channel" in n for n in e.notes)
    assert "reaches nothing" not in " ".join(s.why for s in e.steps)


# --- what v: 1 refuses ---

@pytest.mark.parametrize("name, want", [("usage", "v: 2"), ("lock", "not applied yet"), ("never", "not applied yet"), ("providers", "not applied yet"),
                                        ("capabilities", "wi-brain-scope-adoption-state"), ("quiet", "quiet_hours"),
                                        ("rules", "source/rules/scopes"), ("members", "members.yaml")])
@pytest.mark.parametrize("strict, v", [("0", 1), ("1", 1), ("0", 2), ("1", 2)])
def test_a_setting_nobody_reads_is_refused_on_a_container(brain, monkeypatch, name, want, strict, v):
    if (name, v) == ("usage", 2):
        pytest.skip("read from v: 2 on")
    monkeypatch.setenv("BRAIN_STRICT", strict)
    (brain / scopes.FILE).write_text(f"v: {v}\nscopes:\n  finance: {{type: unit, {name}: {{x: 1}}}}\n", encoding="utf-8")
    errors, _ = scopes.check(brain)
    assert len(errors) == 1 and errors[0].startswith(f"scope finance: {name} ") and want in errors[0]


def test_a_setting_nobody_reads_is_refused_on_a_project_and_the_others_stay(brain, monkeypatch):
    monkeypatch.setenv("BRAIN_STRICT", "0")
    (brain / projects.REGISTRY).write_text("lab: {root: ., usage: {sessions: 2}, never: {x: {}}, tomorrow: 1}\n",
                                           encoding="utf-8")
    assert [e for e in projects.check(brain) if "never" in e] and not [e for e in projects.check(brain) if "usage" in e]
    assert not [e for e in projects.check(brain) if "tomorrow" in e]   # a newer brain's key: a note, as before


def test_v3_is_a_newer_brains_and_gives_no_setting(brain):
    (brain / scopes.FILE).write_text(TREE.replace("v: 2", "v: 3"), encoding="utf-8")
    assert schema.newer(scopes.FILE, 3, 2) in scopes.check(brain)[0]
    assert governor.caps(governed(brain), "ledger-ui")["sessions"] == 3


def test_a_cap_on_a_group_is_checked(brain):
    errors, warnings = scopes.check(brain)
    assert errors == []
    assert warnings == ["project ledger-ui: usage.sessions 3 changes nothing: above 2: a guard only tightens",
                        "scope acme: usage.sessions 6 changes nothing: above 4: a guard only tightens"]
    (brain / scopes.FILE).write_text(TREE.replace("sessions: 4", "sessions: few"), encoding="utf-8")
    assert scopes.check(brain)[0] == ["scope pro: usage.sessions: a whole number of 0 or more"]


@pytest.mark.parametrize("engine, want", [({}, "not set"), ({"min": "v0.14.0"}, "v0.14.0"), ({"min": "v0.15.0"}, "")])
def test_a_group_holds_a_setting_once_every_engine_reads_it(brain, engine, want):
    (brain / config.FILE).write_text(json.dumps({"v": 1, "engine": engine}), encoding="utf-8")
    errors, _ = scopes.check(brain)
    assert len(errors) == (2 if want else 0) and all(want in e and "engine.min" in e for e in errors)


def test_a_projects_own_cap_waits_for_the_engine_that_reads_it(brain):
    """warn and critical everywhere, any cap at v: 2 once it reaches a project under it."""
    def wrong(registry, v, least=None):
        (brain / config.FILE).write_text(json.dumps({"v": 1, "engine": {"min": least} if least else {}}), encoding="utf-8")
        (brain / scopes.FILE).write_text(f"v: {v}\n", encoding="utf-8")
        (brain / projects.REGISTRY).write_text(registry, encoding="utf-8")
        return [e.split(" is applied")[0] for e in projects.check(brain) if "engine.min" in e]
    alone = "lab: {root: .}\nledger: {root: ../ledger, usage: {sessions: 2}}\n"
    under = alone + "ui: {root: ../ui, parent: ledger}\n"
    assert (wrong(alone, 1), wrong(alone, 2), wrong(under, 1)) == ([], [], [])
    assert wrong(under, 2) == ["project ledger: usage"] and wrong(under, 2, "v0.15.0") == []
    assert wrong(alone.replace("sessions", "warn"), 1) == ["project ledger: usage.warn"]


def test_the_schema_says_what_brain_scopes_reads():
    s = schema.load("scopes")
    node = s["$defs"]["container"]["properties"]
    applied = {k.name.split(".")[0] for k in KEYS if k.since}
    assert set(node) == scopes.NODE_KEYS | (applied & inherit.NODE_SETTINGS)
    assert set(node["usage"]["properties"]) == set(governor.LOWER_ONLY)
    assert schema.known_v("scopes") == scopes.KNOWN_V == inherit.SETTINGS_V
    assert schema.check("scopes", graph.load_yaml(TREE))[0] == []


# --- the command ---

def test_brain_scope_explain(brain, monkeypatch, capsys):
    monkeypatch.chdir(brain)
    assert cli.main(["scope", "explain", "usage.sessions", "--scope", "ledger"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("usage.sessions on ledger: 2  (tighten, min)") and "ledger (projects.yaml): 2  tightened" in out
    assert cli.main(["scope", "explain", "classes.floor", "--scope", "ledger", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["value"] == "confidential" and doc["steps"][0]["node"] == "acme"
    assert cli.main(["scope", "explain"]) == 0
    assert "usage.brainstorms" in capsys.readouterr().out
    assert cli.main(["scope", "explain", "usage", "--json"]) == 0
    assert {k["key"] for k in json.loads(capsys.readouterr().out)["keys"]} >= {"usage.sessions", "usage.warn"}
    assert cli.main(["scope", "explain", "permissions"]) == 0
    assert "brain permissions --explain" in capsys.readouterr().out
    for bad in (["nothing"], ["usage.sessions", "--scope", "nowhere"]):
        with pytest.raises(SystemExit):
            cli.main(["scope", "explain", *bad])


# --- the format's fixtures (tests/fixtures/formats/scopes), at the version before and at this one ---

@pytest.mark.parametrize("v, which, strict", [(1, "older", 0), (1, "newer", 2), (2, "older", 0), (2, "newer", 1)])
def test_scopes_yaml_is_read_at_both_versions(brain, monkeypatch, v, which, strict):
    fixture = Path(__file__).parent / "fixtures" / "formats" / "scopes" / f"v{v}" / f"{which}.yaml"
    (brain / projects.REGISTRY).write_text("lab: {root: .}\nledger: {root: ../ledger, parent: acme}\n", encoding="utf-8")
    (brain / scopes.FILE).write_text(fixture.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("BRAIN_STRICT", "0")
    assert scopes.check(brain)[0] == []
    assert scopes.load(brain).nodes["acme"].parent == "pro"
    assert inherit.effective("usage.sessions", "ledger", inherit.source(brain)).value == (4 if v == 2 else 8)
    monkeypatch.setenv("BRAIN_STRICT", "1")
    errors = scopes.check(brain)[0]
    assert len(errors) == strict and all("unknown" in e for e in errors), errors


def test_a_prefix_gives_one_shape_and_the_engines_own_leaves(brain, capsys):
    """One leaf or several, a prefix prints a list; a leaf prints its own document."""
    def doc(*args):
        assert cli.main(["scope", "explain", *args, "--scope", "lab", "--json"]) == 0
        return json.loads(capsys.readouterr().out)
    from brain import gestures
    assert {k["key"] for k in doc("automation.levels")["keys"]} == {f"automation.levels.{a.id}" for a in gestures.CATALOGUE}
    assert len(doc("usage")["keys"]) == 4 and doc("brief.classes")["keys"] and doc("brief.agent_models")["keys"]
    (brain / projects.REGISTRY).write_text("lab: {root: ., notify: {levels: {critical: []}}}\n", encoding="utf-8")
    assert [k["key"] for k in doc("notify.levels")["keys"]] == ["notify.levels.critical"]
    assert doc("notify.levels.critical")["key"] == "notify.levels.critical"


def test_at_a_folder_inside_a_project_answers_for_that_project(brain, capsys):
    inside = brain.parent / "ledger" / "src" / "deep"
    inside.mkdir(parents=True)
    for folder, want in ((inside, ("ledger", 2)), (brain.parent, ("global", 8))):
        assert cli.main(["scope", "explain", "usage.sessions", "--at", str(folder), "--json"]) == 0
        got = json.loads(capsys.readouterr().out)
        assert (got["scope"], got["value"]) == want


def _explained(capsys, *args):
    assert cli.main(["scope", "explain", "usage.sessions", *map(str, args), "--json"]) == 0
    out = capsys.readouterr()
    got = json.loads(out.out)
    return got["scope"], got["value"], out.err


def test_a_folder_is_placed_as_the_usage_guard_places_it(brain, capsys):
    """Nested projects, in a git repo too, production checkouts, and a worktree kept elsewhere."""
    outer, live = brain.parent / "ledger", brain.parent / "live"
    for d in (outer / "nested" / "src", outer / "other", live / "src"):
        d.mkdir(parents=True)
    (outer / "nested" / "src" / "a").write_text("a", encoding="utf-8")
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "x")):
        run_git(outer, *args)
    tree = brain.parent / "elsewhere"
    run_git(outer, "worktree", "add", "-q", str(tree))
    (brain / projects.REGISTRY).write_text(json.dumps({
        "lab": {"root": "."}, "ledger": {"root": "../ledger", "usage": {"sessions": 2}, "production": ["../live"]},
        "nested": {"root": "../ledger/nested", "usage": {"sessions": 1}}}), encoding="utf-8")
    st = governor.settings(str(brain))
    apart = brain.parent / "apart"   # no project: only its git folder lies in one
    (outer / "kept").mkdir()
    run_git(brain.parent, "init", "-q", "--separate-git-dir", str(outer / "kept" / "gits"), str(apart))
    assert governor.project_here(str(apart), st) == ""
    assert _explained(capsys, "--at", apart)[:2] == ("global", 8)
    for d in (outer, outer / "other", outer / "nested", outer / "nested" / "src", live, live / "src", tree,
              tree / "nested" / "src"):
        name = governor.project_here(str(d), st)
        assert _explained(capsys, "--at", d)[:2] == (name, governor.caps(st, name)["sessions"]), d
    assert _explained(capsys, "--at", tree / "nested" / "src")[:2] == ("nested", 1)
    scope, value, err = _explained(capsys, "--at", brain.parent)
    assert (scope, value) == ("global", 8) and "no registered project holds" in err


def test_a_folder_inside_a_checkout_of_the_brain_is_read_as_its_top(brain, tmp_path, monkeypatch, capsys):
    """With no brain named, and in a worktree of the one the machine's pointer names."""
    monkeypatch.delenv("BRAIN_PERSONAL")
    monkeypatch.setenv("BRAIN_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir(exist_ok=True)
    monkeypatch.chdir(brain)
    assert _explained(capsys, "--at", brain / "notes" / "graph")[:2] == _explained(capsys, "--at", brain)[:2] == ("lab", 8)
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "x")):
        run_git(brain, *args)
    tree = tmp_path / "tree"
    run_git(brain, "worktree", "add", "-q", str(tree))
    (tree / config.FILE).write_text(json.dumps({"v": 1, "usage": {"guard": {"sessions": 3}}}), encoding="utf-8")
    paths.personal_file().write_text(json.dumps({"root": str(brain)}), encoding="utf-8")
    assert _explained(capsys, "--at", tree / "notes")[:2] == _explained(capsys, "--at", tree)[:2] == ("lab", 3)


def test_a_folder_of_another_brain_answers_for_global_and_says_so(brain, tmp_path, monkeypatch, capsys):
    other = tmp_path / "second"
    (other / "notes" / "graph").mkdir(parents=True)
    (other / "notes" / "graph" / "schema.yaml").write_text("node_types: [WorkItem]\n", encoding="utf-8")
    (other / projects.REGISTRY).write_text("team: {root: .}\n", encoding="utf-8")
    for args in (("--at", other), ("--at", other / "notes")):
        scope, value, err = _explained(capsys, *args)
        assert (scope, value) == ("global", 8) and "no registered project holds" in err
    monkeypatch.chdir(other)
    assert _explained(capsys)[:2] == ("global", 8)
