"""A registry project's facets (wi-brain-registry-perimeter-key): ``perimeter`` (life, career, enterprise, institution, gov, foundation) and ``distribution`` (own,
distributed) on a project's entry, a read-only one and a scopes.yaml container; brain check names an unknown value (a
note in read mode, an error in strict mode) and refuses a value of the wrong shape; a project without one inherits
the nearest along its scope chain, its own winning; brain projects --json and brain scopes --json carry them, brain
projects --perimeter filters by them. Fictitious names only."""

import json
import shutil

import pytest

from brain import cli, config, projects, scopes

TREE = """\
v: 1
scopes:
  pro: {type: sphere, title: Professional, perimeter: career, distribution: own}
  acme: {type: company, title: ACME SA, parent: pro, perimeter: enterprise}
  home: {type: sphere, title: Personal}
"""
# alpha inherits acme's perimeter and pro's distribution; beta, a sub-project of alpha, declares its own distribution
# and inherits alpha's inherited perimeter; gamma declares its own; up is read only under home; old is a tombstone
REGISTRY = """\
alpha: {root: ., parent: acme}
beta: {root: ../beta, parent: alpha, distribution: distributed}
gamma: {root: ../gamma, parent: acme, perimeter: foundation}
up: {title: upstream, access: read, parent: home, perimeter: life}
old: {title: ended, status: archived, parent: home}
"""
FACET_KEYS = {"perimeter", "perimeter_effective", "perimeter_from", "distribution", "distribution_effective",
              "distribution_from"}


@pytest.fixture
def brain(tmp_path, monkeypatch, store):
    """A brain at tmp_path/root with config.json, the tree above and its registry; read mode unless a test says."""
    root = store.parent.parent
    for name in ("beta", "gamma"):
        shutil.copytree(store, tmp_path / name / "notes" / "graph")
    (root / config.FILE).write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / config.FILE))
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.delenv("BRAIN_SCOPES", raising=False)
    monkeypatch.setenv("BRAIN_STRICT", "0")

    def write(registry: str = REGISTRY, tree: str | None = TREE) -> None:
        (root / "projects.yaml").write_text(registry, encoding="utf-8")
        if tree is not None:
            (root / scopes.FILE).write_text(tree, encoding="utf-8")
        elif (root / scopes.FILE).exists():
            (root / scopes.FILE).unlink()

    write()
    write.root = root
    return write


def _projects_json(root, *extra) -> dict:
    import io
    from contextlib import redirect_stdout
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert cli.main(["--root", str(root), "projects", *extra, "--json"]) == 0
    return {d["name"]: d for d in json.loads(buf.getvalue())["projects"]}


def test_the_keys_and_their_value_lists_are_the_registrys(brain):
    assert projects.PERIMETERS == ("life", "career", "enterprise", "institution", "gov", "foundation")
    assert projects.DISTRIBUTIONS == ("own", "distributed")
    assert {"perimeter", "distribution"} <= set(projects.KEYS)
    assert {"perimeter", "distribution"} <= projects.READ_ONLY_KEYS and {"perimeter", "distribution"} <= scopes.NODE_KEYS
    from brain import contracts
    surface = next(c for c in contracts.registry() if c.id == "projects").surface()
    assert surface["PERIMETERS"] == sorted(projects.PERIMETERS) and surface["DISTRIBUTIONS"] == sorted(
        projects.DISTRIBUTIONS)


def test_known_values_and_missing_ones_pass_the_check(brain, monkeypatch):
    for mode in ("0", "1"):
        monkeypatch.setenv("BRAIN_STRICT", mode)
        assert projects.check(brain.root) == []
        assert scopes.check(brain.root) == ([], [])
    brain("alpha: {root: .}\n", tree=None)   # a registry as the previous release wrote it: no facet anywhere
    assert projects.check(brain.root) == [] and scopes.check(brain.root) == ([], [])
    assert {k: v for k, v in _projects_json(brain.root)["alpha"].items() if k in FACET_KEYS} == dict.fromkeys(
        FACET_KEYS)


@pytest.mark.parametrize("where, registry, tree", [
    ("project alpha", "alpha: {root: ., perimeter: PLACE}\n", None),
    ("project up", "alpha: {root: .}\nup: {title: upstream, access: read, perimeter: PLACE}\n", None),
    ("scope pro", "alpha: {root: ., parent: pro}\n", "v: 1\nscopes:\n  pro: {type: sphere, perimeter: PLACE}\n"),
])
def test_an_unknown_value_is_a_note_in_read_mode_an_error_in_strict_mode(brain, monkeypatch, capsys, where,
                                                                         registry, tree):
    value = 'galaxy "5%" $HOME <&amp;>'   # a later engine's word, or a typo; quotes and entities kept as written
    text = registry.replace("PLACE", json.dumps(value))
    brain(text, tree.replace("PLACE", json.dumps(value)) if tree else None)
    want = f"{where}: perimeter {value!r} is not one of life, career, enterprise, institution, gov, foundation"

    def errors():
        return scopes.check(brain.root)[0] if where.startswith("scope") else projects.check(brain.root)

    monkeypatch.setenv("BRAIN_STRICT", "0")
    capsys.readouterr()
    assert errors() == []
    assert want in capsys.readouterr().err   # named by the check, kept
    monkeypatch.setenv("BRAIN_STRICT", "1")
    assert errors() == [want]
    # readers keep it as written: what a later engine wrote is never dropped
    tree_ = scopes.load(brain.root)
    nid = where.split()[1]
    assert scopes.facet(tree_, nid, "perimeter") == (value, nid)
    data = _projects_json(brain.root)
    shown = "alpha" if nid == "pro" else nid   # a container's value reaches the project under it
    assert data[shown]["perimeter_effective"] == value


@pytest.mark.parametrize("bad", ["[life]", "''", "3", "{a: b}"])
def test_a_value_that_is_not_a_word_is_an_error_in_both_modes_and_passed_over(brain, monkeypatch, bad):
    brain(f"alpha: {{root: ., parent: pro, distribution: {bad}}}\nup: {{title: u, access: read, perimeter: {bad}}}\n",
          f"v: 1\nscopes:\n  pro: {{type: sphere, distribution: own, perimeter: {bad}}}\n")
    for mode in ("0", "1"):
        monkeypatch.setenv("BRAIN_STRICT", mode)
        assert projects.check(brain.root) == ["project alpha: distribution is one of own, distributed",
                                              "project up: perimeter is one of life, career, enterprise, "
                                              "institution, gov, foundation"]
        assert scopes.check(brain.root)[0] == ["scope pro: perimeter is one of life, career, enterprise, "
                                               "institution, gov, foundation"]
    tree = scopes.load(brain.root)
    assert scopes.facet(tree, "alpha", "distribution") == ("own", "pro")   # the bad own value passed over
    assert scopes.facets(tree, "alpha")["distribution"] is None


def test_every_other_kind_of_entry_refuses_the_keys(brain, monkeypatch):
    monkeypatch.setenv("BRAIN_STRICT", "0")
    brain("alpha: {root: .}\nteam: {title: hosted, tenant: {}, perimeter: enterprise}\n"
          "old: {title: ended, status: archived, distribution: own}\n"
          "notes: {title: mine, kind: knowledge, root: ., perimeter: life}\n", tree=None)
    errors = projects.check(brain.root)
    assert any(e.startswith("tenant team: a tenant mount is opaque") and "perimeter" in e for e in errors)
    assert any(e.startswith("project old") and "distribution" in e for e in errors)
    assert any(e.startswith("project notes: a notes home holds") and "perimeter" in e for e in errors)
    # and its readers agree: an entry that holds none carries none, nor hands one down
    brain("alpha: {root: ., parent: old}\nold: {title: ended, status: archived, parent: pro, perimeter: life}\n"
          "team: {title: hosted, tenant: {}, parent: pro, perimeter: gov}\n")
    tree = scopes.load(brain.root)
    assert scopes.facet(tree, "alpha", "perimeter") == ("career", "pro")   # old's own passed over
    assert scopes.facets(tree, "old") == dict.fromkeys(FACET_KEYS) == scopes.facets(tree, "team")
    assert _projects_json(brain.root, "--perimeter", "career") == {"alpha": _projects_json(brain.root)["alpha"]}
    with pytest.raises(SystemExit, match="no project carries it"):   # an ended project's value is carried by none
        cli.main(["--root", str(brain.root), "projects", "--perimeter", "galaxy"])


def test_a_project_inherits_the_nearest_value_along_its_chain_its_own_winning(brain):
    tree = scopes.load(brain.root)
    got = {n: (scopes.facet(tree, n, "perimeter"), scopes.facet(tree, n, "distribution"))
           for n in ("alpha", "beta", "gamma", "up", "home", "acme")}
    assert got == {
        "alpha": (("enterprise", "acme"), ("own", "pro")),        # the nearest container's, a farther one's
        "beta": (("enterprise", "acme"), ("distributed", "beta")),  # through its parent project; its own wins
        "gamma": (("foundation", "gamma"), ("own", "pro")),       # its own over its container's
        "up": (("life", "up"), (None, None)),                     # a read-only project's own
        "home": ((None, None), (None, None)),
        "acme": (("enterprise", "acme"), ("own", "pro"))}         # a container inherits too
    brain(REGISTRY.replace("alpha: {root: ., parent: acme}", "alpha: {root: ., parent: acme, perimeter: career}"))
    assert scopes.facet(scopes.load(brain.root), "beta", "perimeter") == ("career", "alpha")   # a parent project's own


def test_brain_projects_json_carries_the_facets_of_every_entry(brain):
    data = _projects_json(brain.root)
    assert set(data) == {"alpha", "beta", "gamma", "up", "old"}
    assert all(FACET_KEYS <= set(d) for d in data.values())
    assert {k: data["beta"][k] for k in FACET_KEYS} == {
        "perimeter": None, "perimeter_effective": "enterprise", "perimeter_from": "acme",
        "distribution": "distributed", "distribution_effective": "distributed", "distribution_from": "beta"}
    assert (data["up"]["perimeter"], data["up"]["perimeter_effective"]) == ("life", "life")
    assert data["old"]["perimeter_effective"] is None   # a tombstone holds no facet; home declares none


def test_brain_projects_prints_the_facets_and_where_they_come_from(brain, capsys):
    assert cli.main(["--root", str(brain.root), "projects"]) == 0
    out = capsys.readouterr().out
    beta = out.split("\nbeta ", 1)[1].split("\ngamma ", 1)[0]
    assert "enterprise (from acme)" in beta and "distributed" in beta and "distributed (from" not in beta
    up = out.split("\nup ", 1)[1]
    assert "life" in up and "(from" not in up.split("\nold ", 1)[0]


def test_perimeter_filters_by_the_own_or_inherited_value(brain, capsys):
    assert set(_projects_json(brain.root, "--perimeter", "enterprise")) == {"alpha", "beta"}
    assert set(_projects_json(brain.root, "--perimeter", "foundation")) == {"gamma"}
    assert set(_projects_json(brain.root, "--perimeter", "life")) == {"up"}   # a read-only project too
    assert _projects_json(brain.root, "--perimeter", "gov") == {}   # a known value no project carries: none
    assert cli.main(["--root", str(brain.root), "projects", "--perimeter", "gov"]) == 0
    assert "no project of perimeter gov" in capsys.readouterr().out
    # the parent's flags after the subcommand, and --project narrowing first
    assert set(_projects_json(brain.root, "--perimeter", "enterprise", "--project", "beta")) == {"beta"}
    assert _projects_json(brain.root, "--perimeter", "foundation", "--project", "beta") == {}


@pytest.mark.parametrize("argv, other", [(["--keys"], "--keys"), (["--absent"], "--absent"),
                                         (["clone"], "projects clone"), (["clone", "--apply"], "projects clone")])
@pytest.mark.parametrize("value", ["life", "enterprize"])
def test_perimeter_with_another_mode_is_refused_never_ignored(brain, capsys, argv, other, value):
    """--keys, --absent and clone list no registry entry: --perimeter there is an error naming both flags (exit
    non-zero), a known value or a typo alike, before anything runs (clone --apply clones nothing)."""
    with pytest.raises(SystemExit) as exc:
        cli.main(["--root", str(brain.root), "projects", "--perimeter", value, *argv])
    assert str(exc.value) == f"brain: --perimeter filters the registry's listing: it does not go with {other}"
    assert capsys.readouterr().out == ""


def test_perimeter_refuses_a_typo_and_keeps_a_value_the_registry_carries(brain, monkeypatch):
    with pytest.raises(SystemExit, match="--perimeter 'enterprize' is not one of life, career"):
        cli.main(["--root", str(brain.root), "projects", "--perimeter", "enterprize"])
    brain(REGISTRY.replace("perimeter: foundation", "perimeter: galaxy"))   # a later engine's value
    assert set(_projects_json(brain.root, "--perimeter", "galaxy")) == {"gamma"}
    # carried by the registry, not by the one entry --project keeps: no match, never a refusal
    assert _projects_json(brain.root, "--perimeter", "galaxy", "--project", "beta") == {}


def test_project_reads_the_registrys_tree_not_the_projects_folder(brain, monkeypatch, tmp_path, capsys):
    """Run outside any brain (no --root, the registry from BRAIN_PROJECTS), --project moves the root to the project's
    own folder, which holds a config.json of its own and no scopes.yaml: the facets still come from the brain's tree,
    beside the registry."""
    monkeypatch.delenv("BRAIN_CONFIG")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "beta" / config.FILE).write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    assert cli.main(["projects", "--project", "beta", "--json"]) == 0
    beta = json.loads(capsys.readouterr().out)["projects"][0]
    assert beta["root"] == str((tmp_path / "beta").resolve())   # the case: the root moved to the project's folder
    assert (beta["perimeter_effective"], beta["perimeter_from"]) == ("enterprise", "acme")
    assert (beta["distribution_effective"], beta["distribution_from"]) == ("distributed", "beta")


def test_brain_scopes_json_carries_each_nodes_facets(brain, capsys):
    assert cli.main(["--root", str(brain.root), "scopes", "--json"]) == 0
    nodes = {n["id"]: n for n in json.loads(capsys.readouterr().out)["nodes"]}
    assert all(FACET_KEYS <= set(n) for n in nodes.values())
    assert (nodes["pro"]["perimeter"], nodes["pro"]["perimeter_from"]) == ("career", "pro")
    assert (nodes["alpha"]["perimeter"], nodes["alpha"]["perimeter_effective"], nodes["alpha"]["perimeter_from"]) == (
        None, "enterprise", "acme")
    assert (nodes["beta"]["distribution"], nodes["beta"]["distribution_from"]) == ("distributed", "beta")


def test_without_a_tree_a_project_carries_only_its_own(brain):
    brain("alpha: {root: ., perimeter: life, distribution: own}\nbeta: {root: ../beta}\n", tree=None)
    data = _projects_json(brain.root)
    assert (data["alpha"]["perimeter_effective"], data["alpha"]["perimeter_from"]) == ("life", "alpha")
    assert data["beta"]["perimeter_effective"] is None and data["beta"]["distribution_effective"] is None
