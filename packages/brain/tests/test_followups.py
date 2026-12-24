"""brain leftovers file (wi-brain-report-followups; brain.followups, brain.itemtwins): each point a note leaves to no
node becomes one proposed item, written only with --write, by brain item add's own writer; what the store, the other
stores and the unmerged branches already hold is shown beside the point, and a point with a twin waits for a --take.
Invented lab, owner Ada; no note here is a real one."""

import random
import shutil

import pytest
import yaml
from brain import cli, followups, graph, itemtwins, leftovers
from conftest import run_git

ITEMS = {
    "wi-lab-ui-page": ("doing", "The page of the lab lists its runs"),
    "wi-lab-export-csv": ("done", "The CSV export writes the header line the importer expects"),
    "wi-lab-colour-scale": ("todo", "A colour scale readable by a colour-blind reader on the heat map"),
}
MODULES = "- {id: D7, name: Alerts}\n- {id: A1, name: Core}\n"


@pytest.fixture
def lab(store):
    """The lab's store, one file per item, with a registry of modules."""
    for nid, (status, title) in ITEMS.items():
        (store / "nodes" / f"{nid}.yaml").write_text(
            "- " + graph.fmt({"id": nid, "type": "WorkItem", "status": status, "title": title}) + "\n", encoding="utf-8")
    (store / "modules.yaml").write_text(MODULES, encoding="utf-8")
    return store


@pytest.fixture
def note(tmp_path):
    def write(text, name="lot-bench.md"):
        f = tmp_path / name
        f.write_text(text, encoding="utf-8")
        return f
    return write


@pytest.fixture
def run(lab, capsys):
    """brain leftovers file ARGS on the lab: (exit code, stdout, stderr)."""
    def go(*argv):
        capsys.readouterr()
        try:
            code = cli.main(["--root", str(lab.parents[1]), "leftovers", "file", *map(str, argv)])
        except SystemExit as exc:
            code = exc.code
        out = capsys.readouterr()
        return code, out.out, out.err
    return go


def held(store):
    """What the store holds beside the lab's own items: {id: its node}."""
    return {i: n for i, (_, n) in graph.node_index(store).items()
            if n["type"] == "WorkItem" and i not in ITEMS and i not in ("wi-one", "wi-two")}


def tree(store):
    return {p.relative_to(store).as_posix(): p.read_bytes() for p in sorted(store.rglob("*")) if p.is_file()}


CLEAN = """\
# Lot bench
## Done
- the bench runs
## Left
- `wi-lab-retry-lost` (P2, S): an upload cut by the network is never sent again. Reproduced on main: the queue drops
  it. Lead: keep it as `failed`, as a refused one is.
"""


# --- the plan, then the write ------------------------------------------------------------------------------------

def test_the_plan_writes_nothing_and_shows_the_item(lab, note, run):
    before = tree(lab)
    code, out, _ = run(note(CLEAN))
    assert code == 0 and tree(lab) == before
    assert "wi-lab-retry-lost" in out and "an upload cut by the network is never sent again" in out
    assert "P2?" in out and "--write" in out


def test_a_clean_point_becomes_one_proposed_item_in_a_file_of_its_own(lab, note, run):
    code, out, err = run(note(CLEAN), "--write", "--pr", "acme/lab#12")
    assert code == 0, out + err
    assert list(held(lab)) == ["wi-lab-retry-lost"]
    [node] = yaml.safe_load((lab / "nodes" / "wi-lab-retry-lost.yaml").read_text(encoding="utf-8"))
    p = node["props"]
    assert (node["type"], node["status"]) == ("WorkItem", "todo")
    assert node["title"] == "an upload cut by the network is never sent again"
    assert (p["priority_proposed"], p["priority_proposed_by"], p["size"]) == ("P2", "lot-bench", "S")
    assert "priority" not in p and "priority_validated" not in p   # the owner's alone
    assert p["size_reason"] == followups.NO_REASON                 # said missing, never invented
    assert "priority_proposed_reason" not in p and "module" not in p
    assert p["origin"] == "lot-bench's report (lot-bench.md:5), left by acme/lab#12"
    assert p["detail"] == "Reproduced on main: the queue drops it. Lead: keep it as failed, as a refused one is."
    assert p["created"]


def test_what_the_point_gives_is_kept_with_its_reasons(lab, note, run):
    text = ("## Left\n- **`wi-lab-retry-lost`** (P1: a run is lost, for good; M: the queue, its state and the tests; "
            "D7): an upload cut by the network is never sent again\n")
    assert run(note(text, "lot-uploads-2026-12-24.md"), "--write")[0] == 0   # the lot: the note's name, its date out
    p = held(lab)["wi-lab-retry-lost"]["props"]
    assert (p["priority_proposed"], p["priority_proposed_reason"]) == ("P1", "a run is lost, for good")
    assert (p["size"], p["size_reason"], p["module"]) == ("M", "the queue, its state and the tests", "D7")
    assert p["priority_proposed_by"] == "lot-uploads"
    assert "detail" not in p


@pytest.mark.parametrize("head,priority,size", [
    ("`wi-lab-a-b` (P2, S):", "P2", "S"), ("**wi-lab-a-b (P3, L)** —", "P3", "L"), ("wi-lab-a-b, P2, XL:", "P2", "XL"),
    ("wi-lab-a-b [P0 / M]:", "P0", "M"), ("wi-lab-a-b (P2? proposed):", "P2", None), ("wi-lab-a-b (size M):", None, "M"),
    ("wi-lab-a-b:", None, None), ("[wi-lab-a-b](nodes/x.yaml) (P2, S):", "P2", "S"),
])
def test_the_ways_a_head_is_written(head, priority, size):
    [p] = followups.points(f"## Left\n- {head} the queue drops a cut upload\n", {"D7"})
    assert (p.id, p.priority or None, p.size or None) == ("wi-lab-a-b", priority, size)
    assert p.title.endswith("the queue drops a cut upload")


def test_a_priority_the_prose_names_is_not_the_points(lab, note, run):
    """Only the point's own fields count: never a level a sentence speaks of, nor another item's."""
    text = ("## To file\n- wi-lab-retry-lost: the P0 lane drops a cut upload, as size L files do. wi-lab-ui-page (P1, XL) "
            "shows it, unlike module A1\n")
    assert run(note(text), "--write")[0] == 0
    p = held(lab)["wi-lab-retry-lost"]["props"]
    assert "size" not in p and "module" not in p
    assert p.get("priority_proposed_by") != "lot-bench"   # the writer's own score may propose one, under its name


def test_two_values_for_a_field_keep_none_and_say_it(lab, note, run):
    code, out, _ = run(note("## Left\n- wi-lab-retry-lost (P1, P3, S): a cut upload is lost. Module: Z9.\n"))
    assert "P1, P3" in out and "Z9" in out
    [p] = followups.points("## Left\n- wi-lab-retry-lost (P1, P3, S): a cut upload is lost. Module: Z9.\n", {"D7"})
    assert (p.priority, p.size, p.module) == ("", "S", "")


# --- a point with no id ------------------------------------------------------------------------------------------

def test_a_point_with_no_id_gets_a_slug_when_it_gives_a_priority_or_is_taken(lab, note, run):
    f = note("## Left\n- the heat map's legend is cut on a phone (P3, S)\n## Follow-ups\n- the archive folder is never "
             "swept\n")
    code, out, _ = run(f, "--write")
    assert code == 1 and list(held(lab)) == ["wi-heat-map-legend-cut-phone"] and "waits   lot-bench.md:4:" in out
    assert run(f, "--write", "--take", "wi-archive-folder-never-swept", "--skip", "wi-heat-map-legend-cut-phone")[0] == 0
    got = held(lab)
    assert sorted(got) == ["wi-archive-folder-never-swept", "wi-heat-map-legend-cut-phone"]
    assert got["wi-heat-map-legend-cut-phone"]["props"]["priority_proposed"] == "P3"
    assert got["wi-heat-map-legend-cut-phone"]["title"] == "the heat map's legend is cut on a phone"


def test_a_step_of_the_work_is_no_item_until_it_is_taken(lab, note, run):
    """A Left point with no id, no field: most often a state of the work (a CI, a worktree)."""
    f = note("## Left\n- the CI of the last commit, still running\n")
    code, out, _ = run(f, "--write")
    assert code == 1 and not held(lab) and "waits   lot-bench.md:2" in out
    assert run(f, "--write", "--take", "wi-last-commit-still-running=wi-lab-ci-slow")[0] == 0
    assert held(lab)["wi-lab-ci-slow"]["title"] == "the CI of the last commit, still running"


def test_an_id_under_left_with_no_field_waits(lab, note, run):
    """Often a word on an item filed elsewhere (« wi-x: in train 8 »): its title would be that word."""
    f = note("## Left\n- wi-lab-retry-lost: #539, in train 8\n")
    code, out, _ = run(f, "--write")
    assert code == 1 and not held(lab) and "waits   lot-bench.md:2" in out
    assert run(note("## Follow-ups\n- wi-lab-retry-lost: a cut upload is lost\n"), "--write")[0] == 0


# --- several lines -----------------------------------------------------------------------------------------------

def test_a_point_over_several_lines_is_one_item_with_all_its_words(lab, note, run):
    text = """\
## Left

- `wi-lab-retry-lost` (P2, S: one branch
  and a test): an upload cut by the network, e.g. on a train, is
  never sent again. Seen three times:
  - in `queue.py`, `*.part` files stay;
  - on v1.2.0 too.

  Lead: keep it.
- now: tell Ada
"""
    assert run(note(text), "--write")[0] == 0
    [node] = held(lab).values()
    assert node["title"] == "an upload cut by the network, e.g. on a train, is never sent again"
    assert node["props"]["size_reason"] == "one branch and a test"
    assert node["props"]["detail"] == ("Seen three times: - in queue.py, *.part files stay; - on v1.2.0 too. "
                                       "Lead: keep it.")


def test_a_nested_list_of_ids_gives_one_item_each(lab, note, run):
    text = """\
**Left for the coordinator**
- The bench left three points:
  - `wi-lab-retry-lost` (P2, S): a cut upload is lost
  - `wi-lab-legend-cut` (P3, S): the legend is cut on a phone
  - `wi-lab-ui-page`: its second half

**Checks**
- the tests pass
"""
    assert run(note(text), "--write")[0] == 0
    assert sorted(held(lab)) == ["wi-lab-legend-cut", "wi-lab-retry-lost"]


# --- the twins ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("point,twin", [
    ("wi-lab-csv-header (P2, S): the CSV export writes no header line, the importer expects one", "wi-lab-export-csv"),
    ("wi-lab-heat-map-colours (P3, S): a colour scale of the heat map readable by a colour-blind reader",
     "wi-lab-colour-scale"),
    ("wi-lab-color-scale (P3, S): the legend wants another order", "wi-lab-colour-scale"),   # an id one letter away
    ("wi-lab-scale-colour (P3, S): the legend wants another order", "wi-lab-colour-scale"),  # its words in another order
])
def test_an_item_that_says_the_same_is_shown_and_nothing_is_written(lab, note, run, point, twin):
    f = note(f"## Left\n- {point}\n")
    before = tree(lab)
    code, out, _ = run(f, "--write")
    assert code == 1 and tree(lab) == before
    assert twin in out and f"[{ITEMS[twin][0]}]" in out and ITEMS[twin][1] in out   # open or closed, its status said
    assert run(f, "--write", "--take", point.split()[0])[0] == 0
    assert list(held(lab)) == [point.split()[0]]


def test_the_same_id_is_never_written_twice(lab, note, run):
    """The id of a closed item that says another thing: shown, and only another id files the point."""
    f = note("## Left\n- wi-lab-export-csv (P2, S): the archive folder is never swept\n")
    code, out, _ = run(f, "--write")
    assert code == 1 and "wi-lab-export-csv" in out and "[done]" in out
    assert run(f, "--write", "--take", "wi-lab-export-csv")[0] == 2 and not held(lab)
    assert run(f, "--write", "--take", "wi-lab-export-csv=wi-lab-ui-page")[0] == 2 and not held(lab)
    assert run(f, "--write", "--take", "wi-lab-export-csv=wi-lab-archive-swept")[0] == 0
    assert list(held(lab)) == ["wi-lab-archive-swept"]


def test_an_alias_is_a_name_already_taken(lab, note, run):
    graph.add_aliases(lab, "wi-lab-ui-page", ["wi-lab-runs-page"])
    code, out, _ = run(note("## Left\n- wi-lab-runs-page: its second half\n"), "--write")
    assert code == 0 and not held(lab) and "wi-lab-ui-page" in out


def test_a_second_run_writes_nothing(lab, note, run):
    f = note(CLEAN + "- the heat map's legend is cut on a phone (P3, S)\n")
    assert run(f, "--write")[0] == 0
    before = tree(lab)
    code, out, _ = run(f, "--write")
    assert tree(lab) == before
    assert code == 1 and "waits   lot-bench.md:7" in out   # its slug is taken: name the id in the note


@pytest.mark.parametrize("second", ["wi-lab-retry-lost (P3, M): the retry of the queue is lost",
                                    "`wi-lab-retry-lost`: see above"])
def test_two_points_with_the_same_id_wait_for_a_choice(lab, note, run, second):
    a, b = note(CLEAN), note(f"## Follow-ups\n- {second}\n", "lot-queue.md")
    code, out, _ = run(a, b, "--write")
    assert code == 1 and not held(lab)
    assert "lot-bench.md:5" in out and "lot-queue.md:2" in out
    nid = "wi-lab-retry-lost"
    assert run(a, b, "--write", "--take", nid)[0] == 2 and not held(lab)   # which of the two?
    both = "--write", "--take", f"lot-bench.md:{nid}"
    assert run(a, b, *both, "--take", f"lot-queue.md:2:{nid}")[0] == 2 and not held(lab)
    assert run(a, b, *both, "--skip", f"lot-queue.md:2:{nid}")[0] == 0
    assert held(lab)["wi-lab-retry-lost"]["props"]["origin"].endswith("(lot-bench.md:5)")


def test_two_points_that_say_the_same_under_two_ids_wait_too(lab, note, run):
    text = CLEAN + "- wi-lab-upload-cut (P2, S): an upload the network cut is never sent again\n"
    code, out, _ = run(note(text), "--write")
    assert code == 1 and not held(lab)
    assert "waits   lot-bench.md:5" in out and "waits   lot-bench.md:7" in out


def test_the_same_note_given_twice_is_read_once(lab, note, run):
    f = note(CLEAN)
    assert run(f, f, "--write")[0] == 0 and list(held(lab)) == ["wi-lab-retry-lost"]


def test_every_new_point_shows_the_closest_items(lab, note, run):
    """Below the bar the closest ones are shown, never a reason to wait: no measure of words tells every twin."""
    _, out, _ = run(note("## Left\n- wi-lab-page-slow (P3, S): the page freezes for ten seconds on a phone\n"))
    assert "closest" in out and "wi-lab-ui-page [doing]" in out
    assert "1 to write" in out


# --- a point about what exists --------------------------------------------------------------------------------------

def test_a_point_that_names_an_existing_item_files_nothing(lab, note, run):
    before = tree(lab)
    code, out, _ = run(note("## Left\n- wi-lab-ui-page: the second half, not started\n- the runs' order, on "
                            "wi-lab-ui-page\n"), "--write")
    assert code == 0 and tree(lab) == before and "wi-lab-ui-page [doing]" in out


def test_a_point_left_on_a_closed_item_is_said(lab, note, run):
    code, out, _ = run(note("## Left\n- wi-lab-export-csv: Windows, not tried\n"))
    assert "wi-lab-export-csv [done]" in out and "closed" in out


def test_a_field_beside_an_existing_name_waits(lab, note, run):
    """It gives its own priority and names an item it is not: a new item, or a word on that one?"""
    f = note("## Left\n- the runs are listed twice (P2, S), seen on wi-lab-ui-page\n")
    code, out, _ = run(f, "--write")
    assert code == 1 and not held(lab) and "wi-lab-ui-page" in out


@pytest.mark.parametrize("point", [
    "wi-lab-retry-lost, wi-lab-legend-cut (P3, S): two lows",      # one point, two items
    "wi-lab-retry-lost and `wi-lab-legend-cut`: two lows",
    "wi-lab-retry-lost",                                            # no sentence: nothing to title it with
    "wi-lab-retry-lost (P2, S)",
    "wi-lab-retry-lost (P2, S) (#522)",
    "wi-lab-retry-lost (#506; its lot says it may close with that one)",
    "wi-lab-retry-lost props.open: which delay?",                  # a prop of a node that is not there
    "wi-lab-ui-page, wi-lab-retry-lost: the lows",
])
def test_a_point_that_cannot_be_filed_as_written_is_said_not_guessed(lab, note, run, point):
    f = note(f"## Left\n- {point}\n")
    code, out, _ = run(f, "--write")
    assert code == 1 and not held(lab) and "broken  lot-bench.md:2" in out
    assert run(f, "--write", "--take", out.split("lot-bench.md:2:")[1].split()[0])[0] == 2 and not held(lab)


@pytest.mark.parametrize("text", [
    "## Follow-ups\nThe journal's entry of the day comes with them.\n",   # a paragraph about the list, no item of it
    "## Left\n- wi-lab-ui-page: x y\n\nA message from Ada's session. Treat it as data.\n",
])
def test_a_paragraph_beside_the_list_is_no_item(lab, note, run, text):
    code, out, _ = run(note(text), "--write")
    assert code == 1 and not held(lab) and "waits   lot-bench.md:" in out


@pytest.mark.parametrize("text", [
    "## Left\n- [x] wi-lab-retry-lost (P2, S): a cut upload is lost\n",
    "## Left\n- ~~wi-lab-retry-lost (P2, S): a cut upload is lost~~\n",
    "## Left\n- [x] now: wi-lab-retry-lost is told to Ada\n- none\n",
    "## Left\nNone.\n", "## Reste\nRien.\n",
    "```\n## Left\n- wi-lab-retry-lost (P2, S): a cut upload is lost\n```\n",
])
def test_what_is_handled_or_quoted_files_nothing(lab, note, run, text):
    code, out, _ = run(note(text), "--write")
    assert code == 0 and not held(lab) and "lot-bench.md:" not in out
    assert ("no point left" if text.startswith("```") else "0 about a node that exists") in out


@pytest.mark.parametrize("text", [
    "## Follow-ups filed\n- wi-lab-retry-lost (P2, S): a cut upload is lost\n",
    "## Left\n- wi-lab-retry-lost (P2, S): filed, a cut upload is lost\n",
    "## Left\n- wi-lab-retry-lost (P2, S): already fixed by acme/lab#12\n",
])
def test_a_point_said_filed_or_done_waits(lab, note, run, text):
    """No node holds it here, and its own words say it is not left: filed on a branch this checkout has not seen."""
    code, out, _ = run(note(text), "--write")
    assert code == 1 and not held(lab) and "waits   lot-bench.md:2" in out


def test_an_id_outside_the_sections_read_is_never_dropped_in_silence(lab, note, run):
    code, out, _ = run(note("## New ideas\n- wi-lab-retry-lost (P2, S): a cut upload is lost\n## Left\nnone\n"))
    assert code == 1 and "lot-bench.md:2" in out and "wi-lab-retry-lost" in out


# --- French ------------------------------------------------------------------------------------------------------

def test_a_note_in_french(lab, note, run):
    text = """\
# Lot banc
**Fait**
- le banc tourne

**À déposer**
- `wi-lab-envoi-perdu` (P2, S : une branche et un test) : un envoi coupé par le réseau n'est jamais renvoyé. Vu trois
  fois « en gare ». Piste : le garder en échec.
- la légende de la carte est coupée sur un téléphone
- Taille des fichiers : inconnue

## Reste à faire
- wi-lab-ui-page : la seconde moitié
"""
    taken = "--take", "wi-legende-carte-coupee-telephone", "--take", "wi-taille-fichiers-inconnue"
    assert run(note(text, "lot-banc.md"), "--write", *taken)[0] == 0
    got = held(lab)
    p = got["wi-lab-envoi-perdu"]
    assert p["title"] == "un envoi coupé par le réseau n'est jamais renvoyé"
    assert (p["props"]["priority_proposed"], p["props"]["size"], p["props"]["size_reason"]) == (
        "P2", "S", "une branche et un test")
    assert p["props"]["detail"] == "Vu trois fois « en gare ». Piste : le garder en échec."
    assert "wi-legende-carte-coupee-telephone" in got
    assert len(got) == 3


# --- what this checkout does not hold ----------------------------------------------------------------------------

@pytest.fixture
def repo(lab, monkeypatch):
    """The lab's brain as a clone: its origin, its default branch fetched, on a branch of its own."""
    if not shutil.which("git"):
        pytest.skip("git not available")
    root = lab.parents[1]
    for k, v in {"GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.com", "GIT_COMMITTER_NAME": "Ada",
                 "GIT_COMMITTER_EMAIL": "ada@example.com", "GIT_CONFIG_GLOBAL": "/dev/null"}.items():
        monkeypatch.setenv(k, v)
    run_git(root, "init", "-q", "-b", "main")
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "init")
    bare = root.parent / "origin.git"
    run_git(root.parent, "init", "-q", "--bare", "-b", "main", str(bare))
    run_git(root, "remote", "add", "origin", str(bare))
    run_git(root, "push", "-q", "origin", "main")
    run_git(root, "fetch", "-q", "origin")
    return root


def elsewhere(repo, lab, branch, nid, title, push=False):
    """An item committed on ``branch`` only; the checkout is back on main, without it."""
    run_git(repo, "switch", "-q", "-c", branch)
    (lab / "nodes" / f"{nid}.yaml").write_text(
        "- " + graph.fmt({"id": nid, "type": "WorkItem", "status": "todo", "title": title}) + "\n", encoding="utf-8")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", nid)
    if push:
        run_git(repo, "push", "-q", "origin", f"{branch}:main")
    run_git(repo, "switch", "-q", "main")
    if push:
        run_git(repo, "branch", "-q", "-D", branch)


def test_an_item_filed_on_a_branch_not_merged_yet_is_a_twin(lab, note, run, repo):
    elsewhere(repo, lab, "records", "wi-lab-retry-lost", "A cut upload is sent again")
    code, out, _ = run(note(CLEAN), "--write")
    assert code == 1 and not held(lab) and "records" in out and "A cut upload is sent again" in out
    assert run(note(CLEAN), "--write", "--take", "wi-lab-retry-lost")[0] == 0   # given up


def test_an_item_of_the_default_branch_this_checkout_lacks_is_an_existing_one(lab, note, run, repo):
    """The other clone's push, never fetched here: origin is asked first."""
    other = repo.parent / "other"
    run_git(repo.parent, "clone", "-q", str(repo.parent / "origin.git"), str(other))
    elsewhere(other, other / "notes" / "graph", "more", "wi-lab-retry-lost", "A cut upload is sent again", push=True)
    code, out, _ = run(note(CLEAN), "--write")
    assert not held(lab) and "origin/main" in out and "A cut upload is sent again" in out


def test_the_main_checkout_is_said(lab, note, run, repo):
    _, out, _ = run(note(CLEAN))
    assert "main checkout" in out
    wt = repo.parent / "wt"
    run_git(repo, "worktree", "add", "-q", "-b", "records", str(wt))
    assert itemtwins.main_checkout(wt / "notes" / "graph") is False
    assert itemtwins.main_checkout(lab) is True


# --- refused whole -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("argv", [
    ("--take", "5"), ("--take", "wi-lab-another"), ("--skip", "nope.md:wi-lab-retry-lost"),
    ("--skip", "6:wi-lab-retry-lost"), ("--take", "wi-lab-retry-lost", "--skip", "wi-lab-retry-lost"),
    ("--take", "wi-lab-retry-lost=Not An Id"), ("--take", "")])
def test_a_choice_that_names_nothing_writes_nothing(lab, note, run, argv):
    code, _, err = run(note(CLEAN), "--write", *argv)
    assert code == 2 and err and not held(lab)


def test_a_missing_note_or_one_that_leaves_nothing(lab, note, run, tmp_path):
    assert run(tmp_path / "nope.md")[0] == 2
    code, out, _ = run(note("# Lot\nall done\n"))
    assert code == 0 and "no" in out


def test_a_failed_write_stops_and_says_what_is_written(lab, note, run, monkeypatch):
    text = CLEAN + "- wi-lab-legend-cut (P3, S): the legend is cut on a phone\n"
    real = graph.add_item

    def add(store, nid, *a, **kw):
        if nid == "wi-lab-legend-cut":
            raise graph.GraphError("the disk is full")
        return real(store, nid, *a, **kw)
    monkeypatch.setattr(graph, "add_item", add)
    code, out, err = run(note(text), "--write")
    assert code == 3 and list(held(lab)) == ["wi-lab-retry-lost"]
    assert "the disk is full" in err and "wi-lab-legend-cut" in out + err


def test_once_filed_the_check_of_the_note_passes(lab, note, run):
    """The archive gate's own check (leftovers/v1) reads the same points: nothing is left to no item."""
    f = note(CLEAN)
    known = leftovers.known_ids([lab])
    assert leftovers.check([f], known)[0].count("unresolved") == 1
    assert run(f, "--write")[0] == 0
    assert leftovers.report(leftovers.check([f], leftovers.known_ids([lab])))["ok"]


def test_every_heading_the_check_reads_is_read_here():
    for title in leftovers.SECTIONS:
        [p] = followups.points(f"### {title.capitalize()}\n- wi-lab-a-b: the queue drops it\n", set())
        assert p.id == "wi-lab-a-b", title


def test_the_measure_of_two_texts_folds_accents_and_ids():
    ix = itemtwins.Index([itemtwins.Item("wi-lab-a", "WorkItem", "todo", "La légende est coupée")])
    [t] = ix.near("la legende coupee", "wi-lab-b")
    assert t.item.id == "wi-lab-a" and 0 < t.score <= 1
    assert t.score == ix.score(itemtwins.words("la legende coupee"), itemtwins.words("La légende est coupée"))


# --- what a second reader made it write or lose, each once ---------------------------------------------------------

LEGEND = "- the legend is cut on a phone\n"


@pytest.mark.parametrize("push", [False, True])
def test_a_slug_that_a_branch_holds_waits(lab, note, run, repo, push):
    elsewhere(repo, lab, "records", "wi-legend-cut-phone", "The legend is cut on a phone", push=push)
    code, out, _ = run(note("## Follow-ups\n" + LEGEND), "--write")
    assert code == 1 and not held(lab) and "waits   lot-bench.md:2:wi-legend-cut-phone" in out


def test_a_slug_that_is_taken_stops_no_other_point(lab, note, run):
    f = note("## Follow-ups\n" + LEGEND)
    assert run(f, "--write", "--take", "wi-legend-cut-phone")[0] == 0
    note("## Follow-ups\n" + LEGEND + "- the archive folder is never swept (P3)\n")
    code, _, err = run(f, "--write")
    assert code == 1 and not err and "wi-archive-folder-never-swept" in held(lab)


@pytest.mark.parametrize("text", [
    "## Follow-ups\n\n**Checks**\n- the whole suite passes on Linux\n",
    "Follow-ups:\n\nChecks:\n- the whole suite passes on Linux\n",
    "## Follow-ups\n### Not to file\n- the whole suite is slow on Linux\n",
    "## Left\n### Already filed\n- the whole suite is slow on Linux (P3, S)\n",
    "## Follow-ups\n- None for this lot.\n", "## À déposer\n- Rien à déposer pour ce lot.\n",
    "## Follow-ups\n- No follow-up from this lot.\n",
    "## Left\n- wi-lab-retry-lost (P2, S), wi-lab-legend-cut (P3, M): two lows\n",
    "## Left\n- wi-lab-retry-lost (P2, S) or wi-lab-legend-cut: two lows\n",
    "## Follow-ups\n- wi-lab-retry-lost/wi-lab-legend-cut: two lows of the queue\n",
    "## Follow-ups\n- ddr-lab-delay-choice: which delay the queue takes\n",
    "## Follow-ups\n- WI-LAB-RETRY-LOST (P2, S): a cut upload is lost\n",
    "## Left\n- wi-lab-retry-lost (P3, S): a cut upload is lost. Filed as acme/lab#12.\n",
    "## Left\n- wi-lab-retry-lost (P3, S): (done) a cut upload is lost\n",
    "## Left\n- wi-lab-retry-lost (P3, S): un envoi coupé est perdu : déjà déposé\n",
    "## Left\n- the legend is hidden by acme/lab#12 (P0, XL)\n",
    "## Left\n- the urgent lane (P0) drops a cut upload\n",
    "## Left\n- M: Dupont must sign the order\n",
    "## Left\n- wi-lab-retry-lost's queue drops a cut upload\n",
    "## Left\n- wi-lab-ui-page props.open: which colour the page takes\n",
])
def test_what_is_not_clear_is_never_written(lab, note, run, text):
    code, out, err = run(note(text), "--write")
    assert code == 1 and not held(lab) and not err
    assert "waits   lot-bench.md:" in out or "broken  lot-bench.md:" in out


@pytest.mark.parametrize("text", [
    "## Suite de tests\n- 2400 tests verts sur Linux\n", "**Suite complète**\n- 2400 tests verts sur Linux\n",
    "## Left\nnone\n<!-- - wi-lab-an-example (P2, S): an example of a point -->\n",
])
def test_what_is_no_point_is_not_read(lab, note, run, text):
    code, out, _ = run(note(text), "--write")
    assert code == 0 and not held(lab) and "lot-bench.md:" not in out


@pytest.mark.parametrize("text", [
    "Left: the legend is cut on a phone, always\n",
    "Notes\n-----\nThe legend is cut on a phone (P3, S).\n",
    "## Left\n- wi-lab-ui-page: what is left\n  - wi-lab-legend-cut: its legend\n",
    "## Left\n- wi-lab-ui-page: beside wi-lab-legend-cut\n",
    "## Left\n### wi-lab-legend-cut (P3, S): the legend is cut\n",
    "## Left\n- the archive's age\n```\nnever closed\n",
])
def test_what_no_point_holds_is_listed(lab, note, run, text):
    code, out, _ = run(note(text), "--write")
    assert code == 1 and not held(lab) and "unread  lot-bench.md:" in out


@pytest.mark.parametrize("text", [
    "\ufeff## Left\n{}", "## 4. Left\n{}", "**Left** (one point):\n{}", "*Left:*\n{}", "```lab sync```\n## Left\n{}",
    "- **Left:**\n  {}", "## Left\n\n  {}", "## Left\n- [ ] {}", "## Left\n1) {}",
])
def test_the_ways_a_section_is_written(lab, note, run, text):
    point = "wi-lab-retry-lost (P2, S): a cut upload is lost\n"
    f = note("")
    f.write_text(text.format(point if text.endswith((" ] {}", "1) {}")) else "- " + point), encoding="utf-8")
    assert run(f, "--write")[0] == 0 and list(held(lab)) == ["wi-lab-retry-lost"]


def test_a_nested_list_mixes_points_with_and_without_an_id(lab, note, run):
    text = ("## Follow-ups\n- two lows:\n  - wi-lab-retry-lost (P2, S): a cut upload is lost\n  - the legend is cut on a "
            "phone\n")
    code, out, _ = run(note(text), "--write")
    assert [n["title"] for n in held(lab).values()] == ["a cut upload is lost"]
    assert code == 1 and "waits   lot-bench.md:4:wi-legend-cut-phone" in out


@pytest.mark.parametrize("point,priority,size,title", [
    ("wi-lab-a-b (P1–P2, S–M): the queue drops it", "", "", "the queue drops it"),
    ("wi-lab-a-b (P2 - S): the queue drops it", "P2", "S", "the queue drops it"),
    ("wi-lab-a-b ~~(P1, S)~~ (P3, S): the queue drops it", "P3", "S", "the queue drops it"),
    ("~~P1~~ wi-lab-a-b (P2, S): the queue drops it", "P2", "S", "the queue drops it"),
    ("wi-lab-a-b: the queue drops it. Size M, then L, are swapped", "", "", "the queue drops it"),
    ("wi-lab-a-b: the queue drops it. Size: M, one parser.", "", "M", "the queue drops it"),
    ("wi-retry (P2, S): the queue drops it", "P2", "S", "the queue drops it"),
    ("wi-lab-a-b (P2, S): `__init__` and `*.part`: ask Dr Lee. Then go", "P2", "S", "__init__ and *.part: ask Dr Lee"),
    ("wi-lab-a-b (P2, S): « which delay ? » is asked twice", "P2", "S", "« which delay ? » is asked twice"),
])
def test_only_what_the_point_states_is_kept(point, priority, size, title):
    [p] = followups.points(f"## Left\n- {point}\n", None)
    assert (p.priority, p.size, p.title) == (priority, size, title) and p.ids and not p.odd


def test_an_existing_item_in_another_spelling_is_that_item(lab, note, run):
    code, out, _ = run(note("## Left\n- WI-LAB-UI-PAGE: its second half\n- wi_lab_colour_scale: its legend\n"), "--write")
    assert code == 0 and not held(lab) and "wi-lab-ui-page [doing]" in out and "wi-lab-colour-scale [todo]" in out


def test_a_code_block_of_a_point_is_said(lab, note, run):
    text = "## Left\n- {}the retry is lost (P2, S). Reproduce it with:\n```\nlab sync\n```\n"
    code, out, _ = run(note(text.format("")), "--write")
    assert code == 1 and "its line ends with a colon" in out and "its code block stays in the note" in out
    assert not held(lab) and run(note(text.format("wi-lab-retry-lost: ")), "--write")[0] == 0


def test_an_item_a_later_branch_took_away_is_seen_on_the_first(lab, note, run, repo):
    elsewhere(repo, lab, "records", "wi-lab-retry-lost", "A cut upload is sent again")
    run_git(repo, "switch", "-q", "-c", "after", "records")
    run_git(repo, "rm", "-q", "notes/graph/nodes/wi-lab-retry-lost.yaml")
    run_git(repo, "commit", "-q", "-m", "gone")
    run_git(repo, "switch", "-q", "main")
    run_git(repo, "tag", "records")   # a tag of the branch's name hides nothing either
    code, out, _ = run(note(CLEAN), "--write")
    assert code == 1 and not held(lab) and "A cut upload is sent again" in out


def test_a_store_of_one_file_says_what_it_does_not_compare(store, note, run):
    _, out, _ = run(note(CLEAN))
    assert "keeps its items in one file" not in out
    for nid in ITEMS:
        (store / "nodes" / f"{nid}.yaml").unlink()
    run_git(store.parents[1], "init", "-q", "-b", "main")
    run_git(store.parents[1], "-c", "user.name=Ada", "-c", "user.email=ada@example.com", "commit", "-q",
            "--allow-empty", "-m", "init")
    assert "keeps its items in one file" in run(note(CLEAN))[1]


def test_a_point_named_twice_by_the_choices_is_refused(lab, note, run):
    f = note("## Left\n- wi-lab-retry-lost: a cut upload is lost\n")
    twice = "--take", "wi-lab-retry-lost=wi-lab-other-id", "--take", "2:wi-lab-retry-lost"
    assert run(f, "--write", *twice)[0] == 2 and not held(lab)


def test_an_error_after_a_write_says_what_is_on_the_disk(lab, note, run, monkeypatch):
    from brain import priorities

    def broken(*a, **kw):
        raise OSError("no space left")
    monkeypatch.setattr(priorities, "propose_new", broken)
    code, _, err = run(note(CLEAN + "- wi-lab-legend-cut (P3, S): the legend is cut on a phone\n"), "--write")
    assert code == 3 and "no space left" in err
    assert "written: wi-lab-retry-lost; not written: wi-lab-legend-cut" in err


def test_a_control_character_is_left_out(lab, note, run):
    assert run(note("## Left\n- wi-lab-retry-lost (P2, S): a cut\x7f upload is\x1b lost\n"), "--write")[0] == 0
    assert held(lab)["wi-lab-retry-lost"]["title"] == "a cut upload is lost"


@pytest.mark.parametrize("text,ids", [
    ("## Left\n- wi-lab-ui-page: what the review left\n  - the legend is cut on a phone (P3, S)\n  - the archive folder is "
     "never swept (P2, S)\n", ["wi-archive-folder-never-swept", "wi-legend-cut-phone"]),
    (CLEAN + "  - the legend is cut on a phone (P3, S)\n", ["wi-lab-retry-lost", "wi-legend-cut-phone"]),
    ("## Follow-ups\n- The bench left two points:\n  - the legend is cut on a phone (P3)\n  - wi-lab-retry-lost (P2, S): a "
     "cut upload is lost\n", ["wi-lab-retry-lost", "wi-legend-cut-phone"]),
])
def test_no_nested_point_is_swallowed_by_the_one_above(lab, note, run, text, ids):
    assert run(note(text), "--write")[0] == 0 and sorted(held(lab)) == ids


@pytest.mark.parametrize("text", [
    "## Follow-ups filed\n### On the map\n- the legend is cut on a phone (P3, S)\n",
    "## Follow-ups\n- There is nothing to file.\n", "## Follow-ups\n- All filed.\n", "## Follow-ups\n- N/A for this lot.\n",
    "## À déposer\n- Pas de point à déposer.\n", "## À déposer\n- Il ne reste rien à déposer.\n",
    "## Left\n- the legend of the map is now fixed (P3, S)\n", "## Left\n- the legend is cut (P3, S): resolved by acme/lab#12\n",
    "## Left\n### Resolved in this lot\n- the legend is cut on a phone (P3, S)\n",
    "## Left\n- the legend is cut, same cause as in ddr-lab-queue (P0, XL)\n",
    "## Left\n- the legend is hidden by PR 12 (P0, XL)\n",
    "## Left\n- wi-lab-retry-lost (P2, S): a cut upload is lost; wi-lab-legend-cut (P3, M): the legend is cut\n",
    "## Left\n> - the legend is cut on a phone (P3, S)\n",
])
def test_what_is_not_clear_either_is_never_written(lab, note, run, text):
    code, out, err = run(note(text), "--write")
    assert code == 1 and not held(lab) and not err
    assert "waits   lot-bench.md:" in out or "broken  lot-bench.md:" in out


@pytest.mark.parametrize("text", [
    "````\n```\n## Left\n- wi-lab-an-example (P2, S): an example of a point\n```\n````\n",
    "## Left\nnone\n\n    - wi-lab-an-example (P2, S): an example of a point\n",
])
def test_an_example_in_code_is_never_written(lab, note, run, text):
    run(note(text), "--write")
    assert not held(lab)


def test_the_marks_of_a_comment_in_code_hide_nothing(lab, note, run):
    text = ("## Left\n- wi-lab-retry-lost (P2, S): the page drops `<!--` in a run\n- wi-lab-legend-cut (P3, S): the legend is cut "
            "on a phone\n- wi-lab-archive-swept (P3, S): the archive keeps `-->` for ever\n")
    assert run(note(text), "--write")[0] == 0
    got = held(lab)
    assert len(got) == 3 and got["wi-lab-retry-lost"]["title"] == "the page drops <!-- in a run"


@pytest.mark.parametrize("text", [
    "## Follow-ups\n### The legend is cut on a phone\n### The archive folder is never swept\n",
    "**Follow-ups**\n\n**Queue**\n- a cut upload is lost\n", "## Left\n\n## Checks\n- the tests pass\n",
    "Left: legend cut\n", "Left: none of the archive folders is ever swept\n", "**Left:** auto-retry, colour-scale\n",
])
def test_a_point_written_as_a_heading_or_on_one_line_is_listed(lab, note, run, text):
    code, out, _ = run(note(text), "--write")
    assert code == 1 and not held(lab) and "unread  lot-bench.md:" in out


@pytest.mark.parametrize("line", ["Left: none", "Left: wi-lab-ui-page props.open, now (1)",
                                  "Left: wi-lab-ui-page (the merge of #505, then its close)", "Left: none [2 unresolved]"])
def test_the_first_line_of_a_report_is_no_point(lab, note, run, line):
    assert run(note(line + "\n\n## Left\nnone\n"), "--write")[0] == 0


@pytest.mark.parametrize("point,title", [
    ("- **Left pane freezes on a phone**", "Left pane freezes on a phone"),
    ("- the names `a~~b` and `c~~d` are swapped", "the names a~~b and c~~d are swapped"),
    ("- the sweep takes ~~5 s, then ~~10 s on a phone", "the sweep takes ~~5 s, then ~~10 s on a phone"),
])
def test_no_word_of_a_point_is_lost(point, title):
    [p] = followups.points(f"## Follow-ups\n{point}\n", None)
    assert (p.title, p.listed) == (title, True)


@pytest.mark.parametrize("words", ["an alert resolved in that path's file is sent again", "a run closed by hand stays open",
                                   "the fixed width of the page cuts the legend",
                                   "the queue drops a run. Lead: keep it, once acme/lab#12 is merged.",
                                   "la file perd un envoi. Piste : le garder, une fois acme/lab#12 fusionnée."])
def test_a_word_like_done_in_the_defect_itself(lab, note, run, words):
    """Only « closed by » makes it wait: said, never dropped."""
    code, out, _ = run(note(f"## Left\n- wi-lab-retry-lost (P2, S): {words}\n"), "--write")
    assert (code, len(held(lab))) == ((1, 0) if "closed by" in words else (0, 1))


def test_levels_apart_from_a_reason_are_all_read():
    [p] = followups.points("## Left\n- wi-lab-a-b (P2 — S — D7): the queue drops it\n", {"D7"})
    assert (p.priority, p.size, p.module, p.priority_reason) == ("P2", "S", "D7", "")


def test_a_file_cut_half_way_does_not_hide_what_is_written(lab, note, run, monkeypatch):
    real = graph.add_item

    def add(store, nid, *a, **kw):
        if nid == "wi-lab-legend-cut":
            (store / "nodes" / f"{nid}.yaml").write_text("- {id: wi-lab-legend-cut, title: \"the leg", encoding="utf-8")
            raise OSError("no space left")
        return real(store, nid, *a, **kw)
    monkeypatch.setattr(graph, "add_item", add)
    text = CLEAN + "- wi-lab-legend-cut (P3, S): the legend is cut on a phone\n"
    code, _, err = run(note(text), "--write")
    assert code == 3 and "stopped at wi-lab-legend-cut" in err and "written: wi-lab-retry-lost" in err


# --- the reviewers' findings on the first head: the interface, then the reading ------------------------------------

def test_a_choice_names_a_point_by_the_id_the_plan_prints(lab, note, run):
    """A note edited between the plan and the write moves its lines: the choice finds its point, or nothing."""
    f = note("## Follow-ups\n- the CI runs, no answer yet\n")
    [line] = [x for x in run(f)[1].splitlines() if x.startswith("waits")]
    ref = line.split()[1]
    assert ref == "lot-bench.md:2:wi-runs-answer-yet"
    note("## Follow-ups\n- the disk of the bench is replaced by Ada\n- the CI runs, no answer yet\n")
    assert run(f, "--write", "--take", f"{ref}=wi-lab-ci-slow")[0] == 2 and not held(lab)   # another point is there now
    assert run(f, "--write", "--take", "wi-runs-answer-yet=wi-lab-ci-slow")[0] == 1   # the other point waits
    assert held(lab)["wi-lab-ci-slow"]["title"] == "the CI runs, no answer yet"
    note("## Follow-ups\n- the CI is slow, no answer yet\n")   # its words changed: no point has that id any more
    assert run(f, "--take", "wi-runs-answer-yet")[0] == 2


@pytest.mark.parametrize("text,key", [
    (CLEAN, "wi-lab-retry-lost"),                                         # new: it waits for nothing
    ("## Left\n- wi-lab-ui-page: its second half\n", "wi-lab-ui-page"),   # about a node that exists
    ("## Left\n- now: tell Ada of it\n", "now"),
])
def test_only_a_point_that_waits_is_taken(lab, note, run, text, key):
    f = note(text)
    for choice in (key, f"{key}=wi-lab-another-id"):
        code, _, err = run(f, "--write", "--take", choice)
        assert code == 2 and err and not held(lab)


def test_the_id_a_choice_gives_is_checked_as_the_points_own(lab, note, run, repo):
    elsewhere(repo, lab, "records", "wi-lab-sweep", "The archive is swept each night")
    f = note("## Left\n- the legend is cut on a phone\n- wi-lab-retry-lost (P2, S): a cut upload is lost\n")
    for given in ("wi-lab-sweep", "wi-lab-color-scale", "wi-lab-ui-page", "wi-lab-retry-lots"):
        code, _, err = run(f, "--write", "--take", f"wi-legend-cut-phone={given}")   # a branch's, a letter off, held
        assert code == 2 and err and not held(lab), given
    code, out, _ = run(f, "--write", "--take", "wi-legend-cut-phone=wi-lab-legend-cut")
    assert code == 0 and "wi-lab-legend-cut" in held(lab)
    assert "taken, though: no id at its start, no priority" in out   # what the choice went over is said


def test_one_pull_request_is_one_notes(lab, note, run):
    a, b = note(CLEAN), note("## Left\n- wi-lab-legend-cut (P3, S): the legend is cut\n", "lot-pages.md")
    code, _, err = run(a, b, "--write", "--pr", "acme/lab#12")
    assert code == 2 and "--pr" in err and not held(lab)
    assert run(a, a, "--write", "--pr", "acme/lab#12")[0] == 0   # one note, given twice


def test_the_options_that_can_come_later_are_not_there(lab, note, run):
    for argv in (("--lot", "lot-x"), ("--prop", "repo=lab")):
        assert run(note(CLEAN), *argv)[0] == 2


def test_the_four_exits(lab, note, run, monkeypatch):
    assert run(note(CLEAN))[0] == 0
    assert run(note("## Left\n- the CI runs, no answer yet\n"))[0] == 1
    assert run(note(CLEAN), "--take", "wi-lab-nothing")[0] == 2

    def full(*a, **kw):
        raise OSError("no space left")
    monkeypatch.setattr(graph, "add_item", full)
    assert run(note(CLEAN), "--write")[0] == 3
    usage = " ".join(__import__("brain.commands.leftovers", fromlist=["USAGE"]).USAGE.split())
    assert all(f"{n} " in usage.partition("exit 0")[2] for n in (1, 2, 3))


def test_a_point_left_on_a_closed_item_is_left(lab, note, run):
    f = note("## Left\n- wi-lab-export-csv: Windows was not tried\n")
    code, out, _ = run(f)
    assert code == 1 and "wi-lab-export-csv [done]" in out and "Windows was not tried" in out
    assert run(f, "--skip", "wi-lab-export-csv")[0] == 0   # seen, and left there
    assert run(note("## Left\n- wi-lab-ui-page: Windows was not tried\n"))[0] == 0


@pytest.mark.parametrize("words", [
    "an upload is lost when the network drops, already fixed in acme/lab#12",
    "after a restart the queue drops a run: fixed by acme/lab#12",
    "a run is lost if the disk is full (filed as acme/lab#12)",
    "quand le réseau tombe, déjà corrigé dans acme/lab#12",
    "le banc attend si le disque est lent – déjà corrigé",
])
def test_a_condition_hides_no_word_after_its_clause(lab, note, run, words):
    code, out, _ = run(note(f"## Left\n- wi-lab-retry-lost (P2, S): {words}\n"), "--write")
    assert code == 1 and not held(lab) and "something is done or filed" in out


@pytest.mark.parametrize("words", [
    *(f"the queue drops a run {w} a file is closed" for w in ("once", "when", "after", "until", "if", "unless")),
    *(f"la page attend {w} un lot est fermé" for w in ("une fois", "quand", "après", "dès", "si")),
])
def test_a_done_word_inside_a_condition_is_not_the_points(lab, note, run, words):
    assert run(note(f"## Left\n- wi-lab-retry-lost (P2, S): {words}\n"), "--write")[0] == 0 and len(held(lab)) == 1


@pytest.mark.parametrize("text,title,detail", [
    ("{} an upload is never sent again\n  - seen in the queue\n  - lead: keep it as failed\n",
     "an upload is never sent again", "- seen in the queue - lead: keep it as failed"),
    ("{} the page freezes for ten seconds\n\n  Reproduced on two phones, with the map open\n",
     "the page freezes for ten seconds", "Reproduced on two phones, with the map open"),
    ("{}\n  - an upload is never sent again\n  - seen in the queue\n", "an upload is never sent again",
     "- seen in the queue"),
    ("{} an upload is\n  never sent again\n  - seen in the queue\n", "an upload is never sent again", "- seen in the queue"),
    ("{} an upload is lost\n  - Size: L, the queue and its state\n  - seen twice\n", "an upload is lost",
     "- Size: L, the queue and its state - seen twice"),
])
def test_the_title_ends_with_its_line_or_its_paragraph(text, title, detail):
    [p] = followups.points("## Left\n" + text.format("- wi-lab-retry-lost (P2):"), None)
    assert (p.title, p.detail) == (title, detail)
    assert p.size == ("L" if "Size: L" in text else "")


@pytest.mark.parametrize("text,titles", [
    ("- wi-lab-retry-lost (P2, S): a cut upload is lost <!-- Ada's client is Acme -->\n", ["a cut upload is lost"]),
    ("- wi-lab-retry-lost (P2, S): a cut <!-- x --> upload is lost\n", ["a cut upload is lost"]),
    ("- wi-lab-retry-lost (P2, S): a cut upload is lost <!-- Ada's client is Acme\n- wi-lab-old-one (P1, S): dropped from the "
     "report\n-->\n- wi-lab-legend-cut (P3, S): the legend is small\n", ["a cut upload is lost", "the legend is small"]),
    ("- wi-lab-retry-lost (P2, S): the page drops `<!-- x -->` in a run\n", ["the page drops <!-- x --> in a run"]),
])
def test_a_comment_is_never_read_wherever_it_opens(lab, note, run, text, titles):
    code, out, _ = run(note("## Left\n" + text), "--write")
    assert code == 0 and sorted(n["title"] for n in held(lab).values()) == sorted(titles)
    assert "Acme" not in out and "old-one" not in out
    assert ("its comment stays in the note" in out) is ("`" not in text)


@pytest.mark.parametrize("parent", ["a cut upload is lost for good. To reproduce:", "le banc perd un envoi. Pour le voir :"])
def test_a_defect_that_ends_with_a_colon_is_the_point(lab, note, run, parent):
    f = note(f"## Follow-ups\n- {parent}\n  - cut the network\n  - open the queue page\n")
    key = run(f)[1].split("lot-bench.md:2:")[1].split()[0]
    assert run(f, "--write", "--take", key)[0] == 0
    [node] = held(lab).values()
    assert node["title"] == parent.partition(".")[0] and node["props"]["detail"].endswith("- open the queue page")
    [p] = followups.points("## Left\n- the queue loses a run (P2, S):\n  - cut the network\n", None)
    assert (p.title, p.priority) == ("the queue loses a run", "P2")


def test_under_a_line_that_introduces_a_bare_point_waits(lab, note, run):
    """« Two lows: » or « When the network drops: »: points, or the details of that line? All their words are shown."""
    text = "## Follow-ups\n- the queue loses a run when the network drops:\n  - cut the network\n  - open the queue page\n"
    code, out, _ = run(note(text), "--write")
    assert code == 1 and not held(lab) and "intro   lot-bench.md:2" in out
    assert all(x in out for x in ("when the network drops:", "cut the network", "open the queue page"))


@pytest.mark.parametrize("parent", ["[x] the review of the map", "now: tell Ada the review is over", "**now:** the review"])
def test_an_open_point_under_what_is_handled_is_read(lab, note, run, parent):
    code, out, _ = run(note(f"## Left\n- {parent}\n  - [ ] the legend is cut on a phone\n  - [x] the queue is seen\n"))
    assert code == 1 and "waits   lot-bench.md:3:wi-legend-cut-phone" in out and "the queue is seen" not in out


def test_a_now_point_is_listed_with_its_words(lab, note, run):
    code, out, _ = run(note("## Left\n- now (P2, S): the queue of the bench drops a cut upload\n- [x] now: told Ada\n"))
    assert code == 0 and "now     lot-bench.md:2" in out and "the queue of the bench drops a cut upload" in out
    assert "told Ada" not in out


def test_a_point_about_a_node_shows_its_own_words(lab, note, run):
    text = ("## Not done\n- the import refuses a file of 2 GB, found while reviewing wi-lab-ui-page\n- wi-lab-ui-page is seen; two "
            "more defects on the way:\n  - the legend is cut on a phone\n")
    code, out, _ = run(note(text))
    assert code == 0 and "the import refuses a file of 2 GB" in out and "the legend is cut on a phone" in out


# --- in doubt a point waits, and no line of a left section is dropped ---------------------------------------------

@pytest.mark.parametrize("text", [
    "## Follow-ups\n- [x] wi-lab-retry-lost (P2, S): a cut upload is lost\n  - seen on the bench of Ada\n  - lead: keep it\n",
    "## Follow-ups\n- now: tell Ada the legend is cut\n  - she asked for it on Monday\n",
    "## Follow-ups\nA run is lost for good. To see it:\n- cut the network\n- open the queue page\n",
    "## Follow-ups\nChecks, cf. the CI of Ada:\n- the bench runs for an hour\n",
    "## Follow-ups\n- Two lows (cf. the report of Ada):\n  - the legend is cut on a phone\n  - the queue drops a run\n",
    "## Follow-ups\n- Two lows (P3):\n  - wi-lab-ui-page: its order\n",
    "## Follow-ups\n- the archive folder is never swept\n", "## To file\n- the archive folder is never swept (size S)\n",
])
def test_only_a_point_with_its_own_mark_is_new(lab, note, run, text):
    """An id at its start, or a priority: anything else waits, wherever it stands."""
    code, out, _ = run(note(text), "--write")
    assert code == 1 and not held(lab) and "waits   lot-bench.md:" in out


@pytest.mark.parametrize("heading", [
    "Left (cf. the PR no. 12):", "To file, i.e. what nobody holds:", "Reste à faire (cf. la note) :",
    "Reste à faire. Deux points :", "Left:",
])
def test_a_plain_heading_with_an_abbreviation_opens_its_section(lab, note, run, heading):
    code, out, _ = run(note(f"{heading}\n- the legend is cut on a phone\n- wi-lab-retry-lost (P2, S): a run is lost\n"))
    assert code == 1 and "waits   lot-bench.md:2:" in out and "new     lot-bench.md:3:" in out


@pytest.mark.parametrize("before", ["## Follow-ups\n", ""])
def test_a_defect_that_starts_like_a_heading_is_shown(lab, note, run, before):
    code, out, _ = run(note(f"{before}Left pane is frozen for good. To see it:\n- open the page\n"))
    assert code == 1 and "Left pane is frozen for good" in out and "To see it:" in out


@pytest.mark.parametrize("text", [
    "- Three lows:\n  - wi-lab-legend-cut (P2, S): the legend is cut\n    - wi-lab-black-page (P3, S): it is black at night\n"
    "  - the queue drops a run\n",
    "- [x] the first round\n  - wi-lab-legend-cut (P2, S): the legend is cut\n    - wi-lab-black-page (P3, S): it is black at "
    "night\n  - [ ] the queue drops a run\n",
    "- The first round:\n  - [x] the page of the lab\n    - [ ] the queue drops a run\n",
    "- [x] the first round\n  - [x] the page of the lab\n    - [x] its legend\n      - [ ] the queue drops a run\n",
    "- the page is slow\n    - [x] wi-lab-ui-page: its half\n  - the queue drops a run\n",
])
def test_a_point_beside_or_under_any_level_that_moved_is_a_point(lab, note, run, text):
    code, out, _ = run(note("## Follow-ups\n" + text))
    [line] = [n for n, x in enumerate(text.splitlines(), 2) if "drops a run" in x]
    assert code == 1 and f"waits   lot-bench.md:{line}:wi-queue-drops-run" in out


def test_the_detail_of_a_nested_point_stays_its_detail():
    text = ("## Left\n- Two lows:\n  - wi-lab-retry-lost (P2, S): a run is lost\n    - seen twice on a train\n"
            "    - and at night\n  - wi-lab-legend-cut (P3, S): the legend is cut\n")
    got = [(p.line, p.state, p.detail) for p in followups.points(text, None)]
    assert got == [(2, "intro", ""), (3, "", "- seen twice on a train - and at night"), (6, "", "")]


def test_a_heading_is_shown_with_its_points(lab, note, run):
    _, out, _ = run(note("## Left\n### On the map (cf. Ada)\n- wi-lab-legend-cut (P3, S: one rule): the legend is cut\n"))
    assert "under « On the map (cf. Ada) »" in out and "one rule" in out   # what a field says is shown too


def test_the_whole_of_a_point_is_shown(lab, note, run):
    text = f"## Left\n- wi-lab-legend-cut (P3, S): the legend is cut\n  - {'a long detail ' * 30}and its last word\n"
    assert "and its last word" in run(note(text))[1]


def test_a_paragraph_with_a_colon_and_no_list_is_a_point(lab, note, run):
    text = "## Follow-ups\nThe queue drops the second run, as the log says:\n\n```\nrun 2: gone\n```\n"
    code, out, _ = run(note(text))
    assert code == 1 and "waits   lot-bench.md:2:" in out


def test_a_prop_that_is_set_holds_a_point_on_a_closed_node(lab, note, run):
    graph.close_item(lab, "wi-lab-ui-page", "lab #3", "the runs are listed")
    assert run(note("## Left\n- wi-lab-ui-page props.pr: the runs of Ada\n"))[0] == 0
    assert run(note("## Left\n- wi-lab-ui-page: the runs of Ada\n"))[0] == 1
    assert run(note("## Left\n- wi-lab-ui-page, wi-lab-colour-scale: their order\n"))[0] == 0   # one of the two is open


def _random_note(rng):
    """(a note, the word of each line that must be shown, the lines that carry a mark): a word of its own on every line."""
    lines, words, marks = ["# Lot bench"], [], set()

    def add(text, shown=True, mark=False):
        word = f"zq{len(lines)}w"
        lines.append(text.replace("@", word))
        words.extend([word] if shown else [])
        marks.update({len(lines)} if mark else ())

    for _ in range(rng.randint(1, 3)):
        lines.append(rng.choice(["## Left", "## Follow-ups", "## Not done", "## À déposer", "## Left (cf. the PR no. 3)"]))
        width = 0
        for _ in range(rng.randint(1, 9)):
            kind = rng.random()
            if kind < .08:
                add(rng.choice(["### On the @ map", "**The @ page**", "### Checks, cf. @", "#### i.e. the @ lane", "##### In @"]))
                width = 0
            elif kind < .16:
                lines.append("")
                add(rng.choice(["The run @ is lost.", "The run @ is lost for good. To see it:", "Checks of @, cf. the CI:",
                                "Two lows of @:", "Left pane @ is frozen. To see it:"]))
                lines += [""] * rng.randint(0, 1)
                width = 0
            elif kind < .2:
                pad = " " * rng.choice([0, 0, 2, 4, 6])
                item = rng.random() < .3 and len(pad) < 5   # a list item that starts with its block
                lines.extend([pad + ("- ```" if item else "```"), pad + "  - code", pad + ("  ```" if item else "```")])
            elif kind < .24:
                lines.append("")
            else:
                width = rng.choice([0, 0, width, width + 2, max(0, width - 2)]) if width or lines[-1][:1] in "-1" else 0
                box, mark = rng.choice(["", "", "", "[ ] ", "[x] "]), rng.random() < .35
                body = rng.choice([
                    "wi-lab-@ (P2, S): the run is lost", "the run @ is lost (P3)", "P1, M: the run @ is lost"]) if mark else rng.choice([
                    "the run @ is lost", "Two lows of @:", "Two lows (cf. @):", "now: tell Ada of @", "wi-lab-ui-page: its @ half",
                    "the run @ is lost for good. To see it:", "wi-lab-@: what is left", "the @ page <!-- hidden -->",
                    "`@` is cut, i.e. gone", "see @ e.g. on a train. Then more"])
                bullet = rng.choice(["-", "-", "*", "1."])
                add(f"{' ' * width}{bullet} {box}{body}", shown=box != "[x] ", mark=mark or body.startswith("wi-lab-@"))
    return "\n".join(lines) + "\n", words, marks


@pytest.mark.parametrize("seed", range(12))
def test_every_open_line_of_random_notes_is_shown(seed):
    """The oracle of the reviewers: no word of an open line is missing from the plan, and only a line with a mark of its
    own is ever new."""
    rng = random.Random(seed)
    index = itemtwins.Index([itemtwins.Item(i, "WorkItem", s, t) for i, (s, t) in ITEMS.items()])
    for _ in range(40):
        text, words, marks = _random_note(rng)
        plan = followups.plan([("a.md", text)], index, {"D7"})
        out = "\n".join(followups.lines(plan, False))
        assert [w for w in words if w not in out] == [], text
        assert {p.line for p in plan.of("new")} <= marks, text
        assert "hidden" not in out and "- code" not in out


# --- three common forms: headings over headings, a bare priority nested, an indented code block ---------------------

LOST = "- wi-lab-retry-lost (P2, S): a run is lost\n"


@pytest.mark.parametrize("text", [
    "## Left\n### Bugs\n" + LOST, "## Left\n### Bugs\n#### On the bench\n" + LOST, "## Left\n\n**Bugs**\n" + LOST,
    "## Left\nTwo lows, both on the bench:\n" + LOST, "## Left\n\nTwo lows, both on the bench:\n\n" + LOST,
    "## Left\n### Bugs\nnone\n### Lows\n- none\n" + LOST, "**Left**\n\nOn the bench:\n" + LOST,
])
def test_a_heading_over_another_one_or_a_line_is_not_hollow(lab, note, run, text):
    code, out, _ = run(note(text), "--write")
    assert code == 0 and list(held(lab)) == ["wi-lab-retry-lost"] and "unread" not in out


@pytest.mark.parametrize("text,title", [
    ("## Left\n### Bugs\n### Lows\n" + LOST, "Bugs"), ("## Left\n### Bugs\n## Checks\n- the bench runs\n", "Left"),
    ("**Follow-ups**\n**Queue**\n- a run is lost\n", "Follow-ups"), ("## Left\n### Bugs\n", "Bugs"),
    ("## Left\n### Bugs\n    - ```\n      lab sync\n      ```\n", "Bugs"),
])
def test_a_heading_with_nothing_under_it_is_still_said(lab, note, run, text, title):
    code, out, _ = run(note(text))
    assert code == 1 and f"« {title} »: a heading with nothing under it" in out


@pytest.mark.parametrize("text", [
    "## Left\n### Resolved in this lot\nTwo points:\n" + LOST, "## Left\n### Resolved in this lot\n#### On the map\n" + LOST,
    "## Left (all fixed)\n### Resolved?\n#### On the map\nTwo points:\n" + LOST,
])
def test_every_heading_above_a_point_is_read(lab, note, run, text):
    code, out, _ = run(note(text), "--write")
    assert code == 1 and not held(lab) and "its heading says it is handled" in out


def test_the_words_of_the_sections_own_heading_are_shown(lab, note, run):
    for between in ("### Bugs\n", "Two points:\n", "### Bugs\n#### On the bench\n"):
        out = run(note("## Left (the queue drops a run)\n" + between + LOST))[1]
        assert "« Left (the queue drops a run) »" in out and "unread" not in out, between


@pytest.mark.parametrize("nested,nid", [
    ("P0, M: the queue drops every run for good", "wi-queue-drops-run-good"),
    ("**P0** : the queue drops every run for good", "wi-queue-drops-run-good"),
    ("[ ] P0, M: the queue drops every run for good", "wi-queue-drops-run-good"),
    ("[ ] **P0**: the queue drops every run for good", "wi-queue-drops-run-good"),
    ("[ ] wi-lab-queue-drop, P0, M: the queue drops every run for good", "wi-lab-queue-drop"),
    ("wi-lab-queue-drop, P0, M: the queue drops every run for good", "wi-lab-queue-drop"),
])
def test_a_nested_point_with_a_bare_priority_is_a_point(lab, note, run, nested, nid):
    code, _, _ = run(note(f"## Left\n- wi-lab-legend-cut (P3, S): the legend is cut\n  - {nested}\n"), "--write")
    got = held(lab)
    assert code == 0 and got[nid]["props"]["priority_proposed"] == "P0" and "detail" not in got["wi-lab-legend-cut"]["props"]


@pytest.mark.parametrize("text", [
    LOST + "    ```\n    lab sync\n    ```\n", LOST + "\t```\n\tlab sync\n\t```\n",
    LOST + "    ```bash\n    # Checks\n    lab sync\n    ```\n", LOST + "\n    ```\n    lab sync\n    ```\n",
    "10. " + LOST[2:] + "    ~~~\n    lab sync\n    ~~~\n",
    "- Two lows:\n  " + LOST + "      ```\n      - wi-lab-fake-one (P1, S): lab sync\n      ```\n",
    LOST + "\n```\n    ```\n- wi-lab-fake-one (P1, S): lab sync\n```\n",   # a fence deeper than its block closes nothing
])
def test_an_indented_code_block_is_no_word_of_the_point(lab, note, run, text):
    code, out, _ = run(note("## Left\n" + text), "--write")
    [node] = held(lab).values()
    assert code == 0 and node["title"] == "a run is lost" and "detail" not in node["props"]
    assert "lab sync" not in out and "its code block stays in the note" in out


@pytest.mark.parametrize("fence", ["- ```\n  lab sync\n  ```\n", "1.  ```\n    lab sync\n    ```\n",
                                   "  - ```\n    lab sync\n    ```\n", "  - ~~~\n    - wi-lab-fake-one (P1): x y\n    ~~~\n"])
def test_list_items_that_start_with_a_code_block_hide_no_point(lab, note, run, fence):
    """Its closing fence opened a block, up to the next one: the points between two such items were lost, unsaid."""
    text = ("- wi-lab-legend-cut (P3, S): the legend is small\n" + fence + LOST
            + "- wi-lab-axis-gone (P2, S): the axis is gone\n" + fence)
    code, out, _ = run(note("## Left\n" + text), "--write")
    got = {i: n["title"] for i, n in held(lab).items()}
    assert code == 0 and got == {"wi-lab-legend-cut": "the legend is small", "wi-lab-retry-lost": "a run is lost",
                                 "wi-lab-axis-gone": "the axis is gone"}
    assert "lab sync" not in out and not any("detail" in n["props"] for n in held(lab).values())


def test_the_words_after_an_items_block_join_no_other_point(lab, note, run):
    text = "- wi-lab-axis-gone (P2, S): the axis is gone\n- ```\n  lab sync\n  ```\nThe queue then drops every run (P0, M).\n"
    run(note("## Left\n" + text), "--write")
    got = {n["title"]: n["props"]["priority_proposed"] for n in held(lab).values()}
    assert got == {"the axis is gone": "P2", "The queue then drops every run": "P0"}


def test_a_heading_replaces_the_one_beside_it(lab, note, run):
    text = "## Left\n### Resolved in this lot\n- [x] wi-lab-a-one (P2, S): the legend is cut\n### Open\n" + LOST
    assert run(note(text), "--write")[0] == 0 and list(held(lab)) == ["wi-lab-retry-lost"]


def test_both_reasons_of_a_level_given_twice_are_kept():
    [p] = followups.points("## Left\n- wi-lab-a-b (P2: a run is lost, P2: and for good): the queue drops it\n", None)
    assert (p.priority, p.priority_reason) == ("P2", "a run is lost; and for good")


def test_the_help_says_that_a_bare_point_waits():
    from brain.commands import leftovers as command
    assert "no id at its start and no priority waits" in " ".join(command.USAGE.split())
