"""wi-brain-merge-check-both-lows: the small gaps of brain merge-check's fields both sides changed (brain.mergecheck):
the merge commit read beside the head, what is no mapping or no date, an entry main alone added against another type,
an entry both sides reworded, a value that only changed its form."""

from itertools import count

import pytest

from brain import mergecheck, projects
from brain.inventory import AuditError

from conftest import run_git

NODES = "notes/graph/nodes/work.yaml"
OTHER = '- {id: wi-o, type: WorkItem, title: "O"}\n'


@pytest.fixture
def check(make_repo):
    """``check(was, branch, mains, kept, *later)``: wi-e's fields at the fork, on the branch, on main, in the merge
    commit, then in each later commit of the branch; what the check of the head says."""
    numbers = count()

    def text(fields):
        return OTHER + '- {id: wi-e, type: WorkItem, title: "E"%s}\n' % (f", {fields}" if fields else "")

    def run(was, branch, mains, kept, *later):
        repo = make_repo(f"brain{next(numbers)}", {"notes/graph/schema.yaml": "node_types: [WorkItem]\n",
                                                   NODES: text(was)})
        run_git(repo, "checkout", "-q", "-b", "side")
        make_repo.commit(repo, {NODES: text(branch), "side.md": "x\n"}, msg="the branch")
        run_git(repo, "checkout", "-q", "main")
        make_repo.commit(repo, {NODES: text(mains), "main.md": "x\n"}, msg="main")
        run_git(repo, "checkout", "-q", "side")
        run_git(repo, "merge", "-q", "--no-commit", "-s", "ours", "main")
        make_repo.commit(repo, {NODES: text(kept), "main.md": "x\n"}, msg="the resolution")
        for n, fields in enumerate(later):
            make_repo.commit(repo, {NODES: text(fields), "side.md": f"{n}\n"}, msg="later")
        project = projects.Project(name="demo", root=repo, stores=[repo / "notes" / "graph"])
        r = mergecheck.check(repo, project, "main", fetch=False)
        assert not r["behind"] and r["lost_ids"] == []
        return r
    return run


def lost(r):
    return [x["text"] for x in mergecheck.only_lost(r)]


# --- (1) the merge commit read, not the head alone ---

@pytest.mark.parametrize("was, branch, mains, kept", [
    ("status: todo", "status: doing", "status: done", "status: todo"),        # the merge base's again
    ("status: todo", "status: done", "status: done", "status: todo"),
    ("", "props: {open: ours}", "props: {open: mains}", ""),                  # both added it, neither is there
    ("props: {open: [q0, q1]}", "props: {open: [q0]}", "props: {open: [q1]}", "props: {open: [q0, q1]}"),
], ids=["base-again", "same-value-base-again", "both-added-dropped", "list-base-again"])
def test_a_merge_that_keeps_neither_side_s_value_lost_it(check, was, branch, mains, kept):
    r = check(was, branch, mains, kept)
    assert mergecheck.loses(r) and len(lost(r)) == 1 and lost(r)[0].endswith(mergecheck.NEITHER), r
    assert mergecheck._lost(r) == []   # the push guard refuses no field both sides changed, as before


@pytest.mark.parametrize("was, branch, mains, kept", [
    ("props: {n: 50}", "props: {n: 51}", "props: {n: 52}", "props: {n: 53}"),
    ("props: {n: 50}", "props: {n: 51}", "props: {n: 51}", "props: {n: 52}"),   # one count on each side, added up
    ("", "props: {n: q1}", "props: {n: q1}", 'props: {n: "q1; q2"}'),
], ids=["two-values", "the-same-count", "the-same-text"])
def test_a_third_value_is_a_choice(check, was, branch, mains, kept):
    r = check(was, branch, mains, kept)
    assert not mergecheck.loses(r) and mergecheck.by_eye(r).endswith("(wi-e props.n)")


@pytest.mark.parametrize("was, branch, mains, kept, later", [
    ("status: todo", "status: doing", "status: done", "status: done", "status: todo"),
    ("status: todo", "status: doing", "status: done", "status: todo", "status: doing"),   # put back after the merge
    ("status: todo", "status: done", "status: done", "status: done", "status: dropped"),
], ids=["set-back-later", "repaired-later", "same-value-moved-later"])
def test_what_a_later_commit_chose_in_a_field_both_changed_is_by_eye(check, was, branch, mains, kept, later):
    r = check(was, branch, mains, kept, later)
    assert not mergecheck.loses(r) and mergecheck.by_eye(r).endswith("(wi-e status)")


def test_a_count_the_branch_moved_on_after_the_merge_is_its_own(check):
    """Main counts a lesson 52, the merge keeps it, the branch's next commit counts it 53: the merge lost nothing."""
    r = check("props: {seen: 50}", "props: {seen: 50}", "props: {seen: 52}", "props: {seen: 52}", "props: {seen: 53}")
    assert not mergecheck.loses(r) and mergecheck._lost(r) == []
    assert mergecheck.by_eye(r).endswith("(wi-e props.seen)")   # said, never silent


@pytest.mark.parametrize("was, mains, kept, later", [
    ("props: {seen: 50}", "props: {seen: 52}", "props: {seen: 50}", "props: {seen: 51}"),   # the merge dropped it
    ("props: {seen: 50}", "props: {seen: 52}", "props: {seen: 52}", "props: {seen: 50}"),   # an old copy written back
    ("", "props: {open: q1}", "props: {open: q1}", ""),                                     # the same, no value before
    ("props: {open: [a]}", "props: {open: [a, mains]}", "props: {open: [a, mains]}", "props: {open: [a, later]}"),
    ("props: {cost: 3}", "props: {cost: {est: 3, real: 4}}", "props: {cost: {est: 3, real: 4}}", "props: {cost: {est: 3}}"),
    ("props: {open: {a: 1}}", "props: {open: [mains]}", "props: {open: [mains]}", "props: {open: [later]}"),
    ("props: {open: [a, b]}", "props: {open: [a]}", "props: {open: [a]}", "props: {open: [a, b, c]}"),
    ('props: {open: "q1, q2"}', "props: {open: [q1, q2]}", "props: {open: [q1, q2]}", "props: {open: [z]}"),
    ("props: {c: {a: 1, b: 1}}", "props: {c: {a: 1}}", "props: {c: {a: 1}}", "props: {c: {a: 1, b: 1, z: 1}}"),
    ('props: {d: "Ada: a yes"}', 'props: {d: "Ada: a yes; Ada: b NO"}', 'props: {d: "Ada: a yes; Ada: b NO"}',
     'props: {d: "Ada: a yes; Ada: c yes"}'),   # the form brain decision apply writes an answer in
    ("props: {d: q1}", 'props: {d: "q1; q2"}', 'props: {d: "q1; q2"}', ""),
    ("props: {d: q1}", 'props: {d: "q0; q1; q2"}', 'props: {d: "q0; q1; q2"}', 'props: {d: "q1; q2; q3"}'),
    ("status: todo", "status: done", "status: done", 'title: "no end'),   # the node file no longer parses
    ("", 'props: {d: "Ada: a yes"}', 'props: {d: "Ada: a yes"}', 'props: {d: "Ada: c yes"}'),   # the first answer
    ("", 'props: {d: "A; B"}', 'props: {d: "A; B"}', 'props: {d: "A; C"}'),
    ('props: {d: "q0; q1"}', 'props: {d: "q1; q2"}', 'props: {d: "q1; q2"}', 'props: {d: "q1; q9"}'),
    ("props: {d: [q0]}", 'props: {d: "q0; q1"}', 'props: {d: "q0; q1"}', 'props: {d: "q0; q9"}'),
    ('props: {d: "q0; q1"}', "props: {d: q1}", "props: {d: q1}", 'props: {d: "q0; q1; q9"}'),   # q0, taken out, is back
    ('props: {d: "q0; q1"}', "props: {d: q2}", "props: {d: q2}", "props: {d: q9}"),   # one question for two
], ids=["dropped-then-moved", "old-copy", "old-copy-absent", "entry-dropped-later", "key-dropped-later",
        "entry-of-a-new-list-dropped-later", "removed-entry-back", "text-made-a-list-dropped", "removed-key-back",
        "answer-in-a-text-dropped", "text-with-an-answer-cleared", "answer-before-dropped", "file-unread",
        "first-answer", "first-two-answers", "one-question-for-another", "list-made-a-text", "removed-part-back",
        "one-question-for-two"])
def test_main_s_work_gone_after_the_merge_is_still_lost(check, was, mains, kept, later):
    r = check(was, was, mains, kept, later)
    assert mergecheck.loses(r) and mergecheck._lost(r)


def test_a_field_main_changed_and_the_branch_cleared_after_the_merge_is_by_eye(check):
    r = check("props: {open: q1}", "props: {open: q1}", "props: {open: q2}", "props: {open: q2}", "")
    assert not mergecheck.loses(r) and mergecheck.by_eye(r).endswith("(wi-e props.open)")


@pytest.mark.parametrize("was, mains, later", [
    ("Ada: a yes", "Ada: a yes; Ada: b NO", "Ada: a yes; Ada: c yes; Ada: b NO"),
    ("q1", "q1; q2; q3", "q1; q2; q9; q3"),
    ("Port", "Port: 80", "Port: 80; host too"),
    ("q0; q1", "q1; q2", "q2; q3"),             # q1, the fork's own, answered by the branch
    ("0.12", "0.12.1", "0.13"),                 # one value moved on
    ("cheap", "fast", "fast and cheap"),        # no part taken out: a single value
], ids=["between", "between-two", "glued", "the-fork-s-part-removed", "one-value", "one-value-reworded"])
def test_a_text_that_still_names_what_main_added_is_by_eye(check, was, mains, later):
    was, mains, later = (f'props: {{d: "{x}"}}' for x in (was, mains, later))
    r = check(was, was, mains, mains, later)
    assert not mergecheck.loses(r) and mergecheck._lost(r) == [] and mergecheck.by_eye(r).endswith("(wi-e props.d)")


def test_an_entry_added_beside_main_s_after_the_merge_loses_nothing(check):
    r = check("props: {open: [a]}", "props: {open: [a]}", "props: {open: [a, mains]}", "props: {open: [a, mains]}",
              "props: {open: [a, mains, later]}")
    assert not mergecheck.loses(r) and mergecheck._lost(r) == []


# --- (3), (4) a node whose props is no mapping, a date that does not exist ---

@pytest.mark.parametrize("props", ["a text", "[a, b]", "3"])
def test_props_that_is_no_mapping_is_compared_whole(check, props):
    r = check("", "", f"props: {props}", "")
    assert len(lost(r)) == 1 and lost(r)[0].startswith("wi-e props: ")
    assert check("", "", f"props: {props}", f"props:   {props}")["lost"] == []


def test_a_date_that_does_not_exist_is_read_as_its_text(check):
    bad = "props: {done: 2026-02-30, pr: %s}"
    assert lost(check("", "", bad % 7, "")) == ["wi-e props.done: 2026-02-30", "wi-e props.pr: 7"]
    assert check(bad % 7, bad % 7, bad % 8, bad % 8 + "  ")["lost"] == []
    assert lost(check(bad % 7, bad % 7, bad % 8, bad % 7)) == ["wi-e props.pr: 8"]


def test_a_file_of_main_s_with_a_tag_that_does_not_hold_is_said(check):
    """Never « nothing is lost » of a file no reader loads: the command says it and exits 2."""
    with pytest.raises(AuditError, match="does not load"):
        check("", "", "props: {n: !!int x, pr: 7}", "")


def test_an_edge_with_a_date_that_does_not_exist_is_compared():
    edge = "- {from: wi-a, to: wi-b, type: depends_on, props: {since: 2026-02-30}}"
    spaced = "- {from: wi-a,  to: wi-b, type: depends_on, props: {since: 2026-02-30}}"
    other = "- {from: wi-a, to: wi-b, type: depends_on, props: {since: 2026-02-28}}"
    assert mergecheck._holds({spaced}, edge) and not mergecheck._holds({other}, edge)


# --- (5), (8) main's entry, main's key, against a value of another type ---

@pytest.mark.parametrize("kept, gone", [
    ("ours", True),
    ('"ours; mains"', False),            # the text brain item set writes holds main's entry
    ("[ours, mains]", False),
    ('"ours; the mainsail"', True),
    ('"ours; mains-check"', True),
    ('"ours; mains."', False),
], ids=["dropped", "in-the-text", "in-a-list", "a-longer-word", "a-longer-id", "a-sentence-s-end"])
def test_main_s_entry_against_a_text_the_branch_wrote(check, kept, gone):
    r = check("props: {open: [q0]}", "props: {open: ours}", "props: {open: [q0, mains]}", f"props: {{open: {kept}}}")
    assert lost(r) == (["wi-e props.open: mains" + mergecheck.ALONE] if gone else [])


@pytest.mark.parametrize("branch", ["ours", "[ours]", "3"])
def test_a_mapping_the_branch_wrote_as_another_type_was_chosen_whole(check, branch):
    r = check("props: {cost: {est: 1}}", f"props: {{cost: {branch}}}", "props: {cost: {est: 1, main_est: 3}}",
              f"props: {{cost: {branch}}}")
    assert not mergecheck.loses(r) and mergecheck.by_eye(r).endswith("(wi-e props.cost)")


# --- (6) an entry both sides reworded ---

@pytest.mark.parametrize("was, branch, mains, kept, gone", [
    ("[q0, a]", "[q0 ours, a]", "[q0 mains, a]", "[q0 both of them, a]", []),                  # joined in one entry
    ("[q0, a]", "[q0 ours, a]", "[q0 mains, a]", "[q0 ours, a]", ["q0 mains"]),                # main's wording dropped
    ("[q0, a]", "[q0 ours, a]", "[q0 mains, a, new]", "[q0 joined, a]", ["q0 mains", "new"]),  # one join, two entries
    ("[q0, a]", "[q0 ours, a]", "[q0 mains, a, new]", "[q0 joined, a, new]", []),
    ("[q0, a]", "[q0, a, b]", "[q0 mains, a]", "[q0 other, a, b]", ["q0 mains"]),              # main alone reworded it
    ("[a]", "[a, b]", "[a, new]", "[a, b, other]", ["new"]),                                   # nothing was reworded
    ("[a]", "[a, ours]", "[a, new]", "[a, ours2]", ["new"]),                                   # main only added
    ("[q0, a]", "[a]", "[q0 mains, a]", "[a, other]", ["q0 mains"]),                           # the branch removed it
    ("[q0, a]", "[q0 ours, a]", "[q0 mains, a]", "[q0 ours, a, z]", ["q0 mains"]),             # z joins nothing
], ids=["joined", "ours-kept", "joined-and-one-lost", "joined-and-one-kept", "main-alone", "no-rewording",
        "main-only-added", "branch-removed", "ours-kept-and-a-new-one"])
def test_an_entry_both_sides_reworded(check, was, branch, mains, kept, gone):
    r = check(*(f"props: {{open: {x}}}" for x in (was, branch, mains, kept)))
    assert lost(r) == ([f"wi-e props.open: {'; '.join(gone)}{mergecheck.ALONE}"] if gone else [])
    assert gone or "wi-e props.open" in mergecheck.by_eye(r)


def test_an_entry_written_after_the_merge_joins_nothing(check):
    r = check(*(f"props: {{open: {x}}}" for x in ("[q0]", "[ours]", "[mains]", "[ours]", "[z]")))
    assert lost(r) == [f"wi-e props.open: mains{mergecheck.ALONE}"]


# --- (7) a value that only changed its form ---

@pytest.mark.parametrize("was, branch, mains, kept, gone", [
    ("q0", "[ours]", "[q0, mains]", "[ours, mains]", ""),                       # the base's text, main's first entry
    ("q0", "[ours]", "[q0, mains]", "[ours]", "mains"),
    ("[a]", "[a, b]", "[a, 2026-12-24]", '[a, b, "2026-12-24"]', ""),           # the merge driver quotes a date
    ("[2026-12-01]", "[]", '["2026-12-01", mains]', "[mains]", ""),
    ("{k: 1}", "{k: 1, o: 2}", "{k: 1, d: 2026-12-24}", '{k: 1, o: 2, d: "2026-12-24"}', ""),
], ids=["text-to-list", "text-to-list-lost", "date-entry", "date-of-the-base", "date-of-a-key"])
def test_a_value_that_only_changed_its_form_is_not_lost(check, was, branch, mains, kept, gone):
    r = check(*(f"props: {{open: {x}}}" for x in (was, branch, mains, kept)))
    assert lost(r) == ([f"wi-e props.open: {gone}{mergecheck.ALONE}"] if gone else [])


def test_a_date_the_merge_driver_quoted_is_main_s_value(check):
    r = check("", "props: {pr: 7}", "props: {done: 2026-12-24}", 'props: {pr: 7, done: "2026-12-24"}')
    assert r["lost"] == []
