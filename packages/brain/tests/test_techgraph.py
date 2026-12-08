"""wi-brain-tech-graph: the tech layer added to a brain-made store, brain tech add|limit|why|alternatives|deps|
dependents|rings, the rings view brain sync writes and brain check finds stale (brain.techgraph; docs/tech.md)."""

import json
from pathlib import Path

import pytest
from brain import cli, graph, techgraph

from research_graph.cli import main as rg_main
from research_graph.loader import load_store
from research_graph.schema import load_schema
from research_graph.validate import endpoint_errors

DEFAULT = Path(cli.__file__).parent / "templates" / "schemas" / "default.yaml"
ADR = "adr-2026-01-02-keep-the-cups-in-yaml"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """A brain-made store (brain init's default schema) with the tech layer added by research_graph layers add."""
    root = tmp_path / "lab"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(
        "- {id: wi-bench, type: WorkItem, status: todo, title: Bench the kettle}\n"
        "- {id: wi-lock, type: WorkItem, status: blocked, title: A lock}\n", encoding="utf-8")
    (store / "nodes" / "_generated_decisions.yaml").write_text(
        f"- {{id: {ADR}, type: ADR, status: active, title: Keep the cups in YAML, "
        f"anchor: 'notes/decisions.md#{ADR[4:]}'}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.chdir(root)
    return root, store


def brain(*argv) -> int:
    return cli.main(list(argv))


def _layer(store: Path) -> None:
    assert rg_main(["--store", str(store), "layers", "add", "tech", "--write"]) == 0


def _seed(capsys) -> None:
    assert brain("tech", "add", "tech-yaml-git", "--title", "YAML in git", "--ring", "adopt", "--kind", "format",
                 "--licence", "MIT", "--local", "--switching-cost", "high", "--module", "A1", "--alias", "yaml",
                 "--adr", ADR, "--used-by", "wi-bench") == 0
    assert brain("tech", "add", "tech-pyyaml", "--title", "PyYAML", "--ring", "adopt", "--kind", "library",
                 "--module", "A1") == 0
    assert brain("tech", "add", "tech-store", "--title", "The store", "--ring", "adopt", "--kind", "format",
                 "--module", "B5", "--depends-on", "yaml", "--expertise", "graphs") == 0
    assert brain("item", "link", "tech-yaml-git", "depends_on", "tech-pyyaml", "--edges-file",
                 "edges/tech.yaml") == 0
    assert brain("tech", "add", "tech-graph-db", "--title", "An embedded graph DB", "--ring", "assess", "--kind",
                 "library", "--switching-cost", "medium", "--alternative-to", "tech-yaml-git", "--why-not-now",
                 "no query needs\nmore than two hops", "--trigger", "a walk over 250 ms") == 0
    assert brain("item", "link", "tech-graph-db", "benchmarked_by", "wi-bench", "--edges-file", "edges/tech.yaml") == 0
    assert brain("item", "link", "tech-graph-db", "blocked_by", "wi-lock", "--edges-file", "edges/tech.yaml") == 0
    capsys.readouterr()


def test_the_layer_adds_to_a_brain_store_and_its_writes_pass_the_check(lab, capsys):
    root, store = lab
    _layer(store)
    assert techgraph.supported(store)
    _seed(capsys)
    assert brain("tech", "limit", "tech-yaml-git", "--statement", "A walk of the whole store stays fast",
                 "--metric", "ms per walk", "--threshold", "250", "--measured-by", "ledger:walk_ms") == 0
    assert "asm-lab-a-walk-of-the-whole-store-stays-fast (watchable), tech-yaml-git limited_by it" in \
        capsys.readouterr().out
    g = load_store(store)
    assert endpoint_errors(g, load_schema(store / "schema.yaml")) == []
    assert rg_main(["--store", str(store), "--repo-root", str(root), "check"]) in (0, 1)   # no blocking edge error
    assert "edges/tech.yaml" not in capsys.readouterr().out
    node = graph.node_index(store)["tech-yaml-git"][1]
    assert node["props"] == {"ring": "adopt", "kind": "format", "licence": "MIT", "switching_cost": "high",
                             "local": True, "modules": ["A1"], "aliases": ["yaml"]}
    asm = graph.node_index(store)["asm-lab-a-walk-of-the-whole-store-stays-fast"][1]
    assert asm["type"] == "Assumption" and asm["props"]["class"] == "watchable" and asm["props"]["kind"] == "measure"


def test_why_alternatives_deps_and_dependents(lab, capsys):
    root, store = lab
    _layer(store)
    _seed(capsys)
    assert brain("tech", "why", "YAML") == 0   # an alias, case folded
    out = capsys.readouterr().out
    assert "tech-yaml-git  YAML in git" in out and f"decided by: {ADR}" in out and "used by: wi-bench" in out
    assert "alternatives: tech-graph-db" in out and "depends on: tech-pyyaml [adopt]" in out
    assert brain("tech", "alternatives", "tech-yaml-git", "--json") == 0
    doc = json.loads(capsys.readouterr().out)
    alt = doc["alternatives"][0]
    assert alt["id"] == "tech-graph-db" and alt["why_not_now"] == "no query needs more than two hops"
    assert alt["trigger"] == "a walk over 250 ms" and alt["switching_cost"] == "medium"
    assert [b["id"] for b in alt["benchmarked_by"]] == ["wi-bench"] and alt["blocked_by"][0]["status"] == "blocked"
    assert brain("tech", "deps", "tech-store", "--json") == 0
    doc = json.loads(capsys.readouterr().out)
    assert [(d["id"], d["depth"], d["via"]) for d in doc["declared"]] == [
        ("tech-yaml-git", 1, "tech-store"), ("tech-pyyaml", 2, "tech-yaml-git")]
    assert brain("tech", "dependents", "tech-pyyaml", "--json") == 0
    doc = json.loads(capsys.readouterr().out)
    assert [d["id"] for d in doc["technologies"]] == ["tech-yaml-git", "tech-store"]
    assert [u["id"] for u in doc["used_by"]] == ["wi-bench"] and doc["modules"] == ["A1", "B5"]


def test_a_cycle_of_depends_on_ends(lab, capsys):
    root, store = lab
    _layer(store)
    _seed(capsys)
    assert brain("item", "link", "tech-pyyaml", "depends_on", "tech-store", "--edges-file", "edges/tech.yaml") == 0
    capsys.readouterr()
    doc = techgraph.deps(store, "tech-store")
    assert sorted(d["id"] for d in doc["declared"]) == ["tech-pyyaml", "tech-yaml-git"]


def test_rings_by_ring_module_and_expertise(lab, capsys):
    root, store = lab
    _layer(store)
    _seed(capsys)
    assert brain("tech", "--json") == 0   # bare: the rings
    doc = json.loads(capsys.readouterr().out)
    assert list(doc["rings"]) == ["adopt", "assess"] and doc["count"] == 4
    assert brain("tech", "rings", "--module", "A1", "--json") == 0
    assert [r["id"] for r in json.loads(capsys.readouterr().out)["rings"]["adopt"]] == ["tech-pyyaml",
                                                                                        "tech-yaml-git"]
    assert brain("tech", "rings", "--expertise", "graphs") == 0
    out = capsys.readouterr().out
    assert "1 technology" in out and "tech-store" in out
    assert brain("tech", "--json", "why", "tech-store") == 0   # the parent's --json reaches the subcommand
    assert json.loads(capsys.readouterr().out)["id"] == "tech-store"
    graph.set_item(store, "tech-store", ["props.modules=B5, C2"])   # a string of modules separated by commas
    assert [r["id"] for r in techgraph.rings(store, module="C2")["rings"]["adopt"]] == ["tech-store"]
    graph.set_item(store, "tech-pyyaml", ["props.ring=dormant"])   # a ring a later engine may know: kept, shown other
    assert list(techgraph.rings(store)["rings"]) == ["adopt", "assess", "other"]


@pytest.mark.parametrize("argv,said", [
    (("tech-x", "--title", "X", "--ring", "adopt", "--kind", "lib", "--adr", "adr-none"), "adr-none: unknown node"),
    (("tech-x", "--title", "X", "--ring", "adopt", "--kind", "lib", "--depends-on", "wi-bench"),
     "depends_on wants a Technology"),
    (("tech-x", "--title", "X", "--ring", "adopt", "--kind", "lib", "--alternative-to", "tech-yaml-git"),
     "--why-not-now"),
    (("tech-x", "--title", "X", "--ring", "adopt", "--kind", "lib", "--trigger", "t"), "--alternative-to TECH"),
    (("tech-x", "--title", "X", "--ring", "adopt", "--kind", "Big Lib"), "--kind"),
    (("tech-x", "--title", "X", "--ring", "adopt", "--kind", "lib", "--since", "May"), "--since"),
    (("tech-x", "--title", "X", "--ring", "adopt", "--kind", "lib", "--alias", "YAML"), "answers to this name"),
    (("wi-x", "--title", "X", "--ring", "adopt", "--kind", "lib"), "tech-<slug>"),
    (("tech-yaml-git", "--title", "X", "--ring", "adopt", "--kind", "lib"), "answers to this name already"),
])
def test_add_is_strict_and_writes_nothing_when_refused(lab, capsys, argv, said):
    root, store = lab
    _layer(store)
    _seed(capsys)
    before = {f.name: f.read_bytes() for f in [*(store / "nodes").glob("*.yaml"), *(store / "edges").glob("*.yaml")]}
    assert brain("tech", "add", *argv) == 1
    assert said in capsys.readouterr().err
    after = {f.name: f.read_bytes() for f in [*(store / "nodes").glob("*.yaml"), *(store / "edges").glob("*.yaml")]}
    assert after == before


def test_limit_checkable_with_a_v1_check_and_refused_with_a_bad_one(lab, capsys):
    root, store = lab
    _layer(store)
    _seed(capsys)
    assert brain("tech", "limit", "tech-graph-db", "--statement", "Fits in memory", "--metric", "MB",
                 "--check", "v1:nonsense") == 1
    assert "--check" in capsys.readouterr().err
    assert brain("tech", "limit", "tech-graph-db", "--statement", "Fits in memory", "--metric", "MB",
                 "--check", "v1:measure ledger:db_mb < 512", "--slug", "db-fits") == 0
    node = graph.node_index(store)["asm-lab-db-fits"][1]
    assert node["props"]["class"] == "checkable" and node["props"]["check"] == "v1:measure ledger:db_mb < 512"
    assert brain("tech", "limit", "wi-bench", "--statement", "x", "--metric", "y") == 1
    assert "limited_by wants a Technology" in capsys.readouterr().err


def test_a_store_without_the_layer_says_the_way(lab, capsys):
    root, store = lab
    assert not techgraph.applies(store)
    assert brain("tech", "add", "tech-x", "--title", "X", "--ring", "adopt", "--kind", "lib") == 1
    assert "layers add tech" in capsys.readouterr().err
    assert brain("tech", "why", "tech-x") == 1 and "layers add tech" in capsys.readouterr().err
    assert brain("tech", "rings") == 1


def test_the_view_is_written_by_sync_and_stale_for_check(lab, capsys):
    root, store = lab
    _layer(store)
    _seed(capsys)
    view = root / "notes" / techgraph.FILE
    assert techgraph.stale(root, store, "notes/graph", f"notes/{techgraph.FILE}")
    assert brain("tech", "rings", "--write") == 0
    assert "notes/tech_rings.md written" in capsys.readouterr().out
    text = view.read_text(encoding="utf-8")
    assert text.startswith("# Technology rings\n\nGENERATED by `brain sync`")
    assert "## Adopt (3)" in text and "## Assess (1)" in text and "| `tech-graph-db` An embedded graph DB |" in text
    assert not techgraph.stale(root, store, "notes/graph", f"notes/{techgraph.FILE}")
    assert brain("tech", "rings", "--write") == 0 and "unchanged" in capsys.readouterr().out
    graph.set_item(store, "tech-graph-db", ["props.ring=trial"])
    assert techgraph.stale(root, store, "notes/graph", f"notes/{techgraph.FILE}")
    from brain import projects, views
    from brain.commands import _stores
    stale = views.Stale()
    _stores._tech_warnings(projects.get("lab"), root, store, stale)
    assert stale.views == [("notes/tech_rings.md", "brain sync (or brain tech rings --write)")]
    _stores._write_tech_view(projects.get("lab"), root, store)
    assert "notes/tech_rings.md written" in capsys.readouterr().out and "## Trial (1)" in view.read_text("utf-8")


def test_the_view_is_written_atomically(lab, capsys, monkeypatch):
    root, store = lab
    _layer(store)
    _seed(capsys)
    monkeypatch.setenv("BRAIN_FAULT", "write:disk-full")
    with pytest.raises(OSError):
        techgraph.write(root, store, "notes/graph", f"notes/{techgraph.FILE}")
    assert not (root / "notes" / techgraph.FILE).exists()
    assert not list((root / "notes").glob("*.tmp"))


@pytest.mark.parametrize("value,cell", [
    ("a | b", "a \\| b"), ("two\nlines", "two lines"), ('"quoted" it\'s', '"quoted" it\'s'),
    ("100% of $HOME", "100% of $HOME"), ("<b>&amp;</b>", "&lt;b&gt;&amp;amp;&lt;/b&gt;"), ("", "-"), (None, "-"),
    (True, "yes"), (False, "no"), (["A1", "B5"], "A1, B5"),
])
def test_a_cell_escapes_what_a_markdown_table_would_break_on(value, cell):
    assert techgraph.cell(value) == cell


FIXTURES = Path(__file__).parent / "fixtures" / "stores"


@pytest.mark.parametrize("version", sorted(p.name for p in FIXTURES.iterdir()
                                           if (p / "brain" / "notes" / "graph" / "schema.yaml").is_file()))
def test_a_store_an_older_release_wrote_takes_the_layer_and_reads_alike(tmp_path, version, capsys):
    """Each release's store, as it wrote it: no rings view without the layer (brain sync writes none), then the layer
    added by its plan and a technology written and read on it."""
    import shutil
    store = tmp_path / "graph"
    shutil.copytree(FIXTURES / version / "brain" / "notes" / "graph", store)
    assert not techgraph.applies(store)
    with pytest.raises(techgraph.TechError, match="layers add tech"):
        techgraph.ready(store)
    if "Assumption" not in (graph.load_schema(store).get("node_types") or []):   # a store before the decisions v2
        with pytest.raises(techgraph.TechError, match="layers upgrade decisions .*, then .*layers add tech"):
            techgraph.ready(store)
        assert rg_main(["--store", str(store), "layers", "upgrade", "decisions", "--write"]) == 0
    _layer(store)
    capsys.readouterr()
    techgraph.add(store, "tech-x", "A choice", ring="trial", kind="library")
    assert techgraph.why(store, "tech-x")["ring"] == "trial"
    assert [r["id"] for r in techgraph.rings(store)["rings"]["trial"]] == ["tech-x"]
    assert "tech-x" in techgraph.render_view(store)
