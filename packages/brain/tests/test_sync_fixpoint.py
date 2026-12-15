"""One brain sync leaves nothing stale by the engine's own check (wi-brain-sync-render-before-links): the links graph
is derived from what the same sync writes besides the docs (tests/test_views_fixpoint.py): the hooks the render copies
into the owner's plugin, the Setting nodes, the nodes the premises' step moves. Owner Ada, her invented lab."""

import json

import pytest
import yaml
from brain import cli, links, premiseeval, projects
from conftest import run_git
from test_views_fixpoint import _brain

GUIDE = "docs/hooks.md"
EDGES = "notes/graph/edges/_generated_links.yaml"
SETTING = "cfg:lab:config:guards.deadlines.archive"
PACKS = """\
v: 1
marketplace: {name: lab, description: "Ada's plugins.", owner: {name: ada}}
packs:
  core:
    core: true
    hooks: true
    rules: [rules/global.md]
    claude:
      name: lab-core
      plugin: {displayName: Lab core, description: "Ada's rules."}
      listing: {category: workflow}
"""
RULES = "---\nscope: global\ntitle: Ada's rules\n---\n\n## Language\n<!-- id: rule-language -->\n\nEnglish.\n"
HOOKS = """\
- {id: rule-language, type: Rule, status: active, title: English, anchor: "source/rules/global.md#language"}
- {id: hook-session-end, type: Hook, status: active, title: "capture.sh: the session's end",
   anchor: "plugins/lab-core/hooks/hooks.json#SessionEnd"}
"""
GUIDE_TEXT = f"""\
# Hooks

## The capture

`plugins/lab-core/hooks/capture.sh` writes the session's end.

## The deadlines

`{SETTING}` is how long the archive waits.
"""


@pytest.fixture
def owner(tmp_path, monkeypatch):
    """The fixed point tests' lab as its owner's own brain: a neutral source whose core pack carries the engine's
    hooks, a Hook node anchored at the rendered hooks.json, the Setting type, and a guide that names the hook's script
    and a setting; synced and committed."""
    root = _brain(tmp_path, monkeypatch)
    for rel, text in {
            "config.json": json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"},
                                       "rules": ["plugins/lab-core/rules/global.md"]}) + "\n",
            "source/packs.yaml": PACKS, "source/rules/global.md": RULES,
            "notes/graph/nodes/hooks.yaml": HOOKS, GUIDE: GUIDE_TEXT}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8", newline="\n")
    schema = root / "notes" / "graph" / "schema.yaml"
    schema.write_text(schema.read_text(encoding="utf-8").replace("DDR, Doc]", "DDR, Doc, Hook, Setting]"),
                      encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    assert cli.main(["sync", "--offline"]) == 0
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "the owner's brain")
    return root


def documented(root, nid: str, section: str) -> bool:
    """Whether an edge goes from ``nid`` to the guide's ``section``, which names it or its script."""
    data = yaml.safe_load((root / EDGES).read_text(encoding="utf-8"))
    return {"from": nid, "to": f"doc:lab:{GUIDE}::{section}", "type": "documented_in"} in data


def stale(root) -> list[str]:
    return links.stale(root, root / "notes" / "graph", "lab")


def test_a_pin_move_s_new_hooks_are_linked_by_the_sync_that_renders_them(owner):
    """The links graph read the earlier pin's hooks.json, then the same sync rendered the new one: the Hook node's
    script, and the doc that names it, were linked by the next sync only."""
    hooks = owner / "plugins" / "lab-core" / "hooks" / "hooks.json"
    now = hooks.read_text(encoding="utf-8")
    data = json.loads(now)
    data["hooks"].pop("SessionEnd")   # what an earlier engine rendered: no hook of that event yet
    hooks.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    links.write(owner, owner / "notes" / "graph", "lab")
    assert not documented(owner, "hook-session-end", "the-capture")
    run_git(owner, "commit", "-q", "-am", "as the earlier pin left it")
    assert cli.main(["sync", "--offline"]) == 0
    assert hooks.read_text(encoding="utf-8") == now
    assert documented(owner, "hook-session-end", "the-capture") and stale(owner) == []


def test_a_new_setting_is_linked_by_the_sync_that_writes_its_node(owner):
    assert not documented(owner, SETTING, "the-deadlines")
    f = owner / "config.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    f.write_text(json.dumps({**data, "guards": {"deadlines": {"archive": 12}}}) + "\n", encoding="utf-8")
    assert cli.main(["sync", "--offline"]) == 0
    assert documented(owner, SETTING, "the-deadlines") and stale(owner) == []


def test_a_node_the_premises_step_writes_is_one_more_pass(owner, monkeypatch, capsys):
    guide = owner / GUIDE
    guide.write_text(guide.read_text(encoding="utf-8") + "\n## Later\n\nSee `wi-filed`.\n", encoding="utf-8")

    def files_one(store, *_a, **_k):
        (store / "nodes" / "filed.yaml").write_text(
            "- {id: wi-filed, type: WorkItem, status: todo, title: Filed by the premises}\n", encoding="utf-8")
        return [], []
    monkeypatch.setattr(premiseeval, "sync", files_one)
    capsys.readouterr()
    assert cli.main(["sync", "--offline"]) == 0
    assert "fixed point in 2 pass(es)" in capsys.readouterr().out
    assert documented(owner, "wi-filed", "later") and stale(owner) == []


def test_a_second_sync_changes_nothing(owner):
    assert cli.main(["sync", "--offline"]) == 0
    assert run_git(owner, "status", "--porcelain").strip() == ""


def test_a_refused_render_fails_the_sync_after_the_views_that_do_not_need_it(owner):
    (owner / "source" / "packs.yaml").write_text(PACKS.replace("rules/global.md", "rules/none.md"), encoding="utf-8")
    (owner / GUIDE).write_text(GUIDE_TEXT + "\n## More\n\nText.\n", encoding="utf-8")
    assert cli.main(["sync", "--offline"]) == 1
    assert "::more" in (owner / "notes" / "graph" / "nodes" / "_generated_links.yaml").read_text(encoding="utf-8")


def test_another_repo_pulled_between_the_sync_and_its_check_is_read_once(make_repo):
    """The merger pulls the engine's clone right after a merge: the check that ends a run judges the links that run
    wrote, at the commit it wrote them from; the next run reads the new tip."""
    other = make_repo("engine", {"README.md": "# Engine\n"})

    def files() -> list[str]:
        (_, tree, _), = links.other_trees([projects.Repo("engine", other)], "lab", {"engine"})[0]
        return sorted(tree.files)
    with links.held():
        assert files() == ["README.md"]
        make_repo.commit(other, {"docs/new.md": "# New\n"})
        assert files() == ["README.md"]
    assert files() == ["README.md", "docs/new.md"]
