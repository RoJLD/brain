"""A role per item a session names (wi-brain-session-item-links): assigned, acted, delivered or only mentioned, read
from its transcript, its report and its pull requests; on invented sessions, with test_sessions' app folder."""

import json
import time

import pytest
from test_sessions import C_CLI, CHILD, M_CLI, MASTER, O_CLI, OTHER, _asst, _prompt, _transcript, app  # noqa: F401

from brain import cli, handoverdraft, planviews, sessions, sessionwork

AT = "2026-11-03T10:00:00Z"
LATER = "2026-11-03T12:00:00Z"


def _call(i, command, tool="Bash", at=AT):
    rec = _asst(f"m{i}", 1_000, {"type": "tool_use", "id": f"c{i}", "name": tool, "input": {"command": command}})
    return {**rec, "timestamp": at}


def _result(i, text, error=False, at=AT, **extra):
    return {"type": "user", "timestamp": at, "message": {"content": [
        {"type": "tool_result", "tool_use_id": f"c{i}", "content": text, "is_error": error}]}, **extra}


def _wrote(verb, item, status="doing"):
    return f"{verb}: {item} [{status}]; then brain sync and brain check"


def _said(text):
    return _asst("m-end", 1_000, {"type": "text", "text": text}, stop="end_turn")


def _opened(i, command, number, action="created", at=AT):
    url = f"https://github.com/ada/lab/pull/{number}"
    return [_call(i, command, at=at, tool="PowerShell" if "`\n" in command or "@'\n" in command else "Bash"),
            _result(i, url, at=at, toolUseResult={"stdout": url, "gitOperation": {"pr": {
                "number": number, "url": url, "action": action}}})]


def _report(recs, session="s-1", sr=None, meta=None, at=AT, **kw):
    return sessions.build_report(session, recs, sr or {}, meta or {}, at=at, **kw)


SR = {"prs": [{"repo": "ada/lab", "number": 7, "actions": ["linked", "created"]}]}


# --- the roles ---

def test_a_role_per_item_the_worked_ones_first():
    """Only a write that the command says it did is « acted »: a refusal, a --help, a show and a citation are not."""
    recs = [_call(1, "brain item set wi-set status=doing"), _result(1, _wrote("set", "wi-set")),
            _call(2, "brain item close wi-refused --pr 'lab #3'"), _result(2, "brain: wi-refused: no such node", True),
            _call(3, "brain item close wi-hidden 2>&1 | tail -1; true"), _result(3, "brain: wi-hidden: --pr is needed"),
            _call(4, "brain item set --help; brain item show wi-seen"), _result(4, "wi-seen  [WorkItem todo]"),
            _call(5, "for i in a b; do brain item set wi-loop-$i size=S; done"),
            _result(5, _wrote("set", "wi-loop-a") + "\r\n" + _wrote("set", "wi-loop-b")),
            _call(6, "brain item link wi-from depends_on wi-to", tool="PowerShell"),
            _result(6, "link: wi-from -depends_on-> wi-to; then brain sync and brain check"),
            _call(7, "grep -rn wi-doc docs"), _result(7, _wrote("close", "wi-doc", "done")),
            _said("wi-set is under way; wi-cited can follow, as wi-seen.")]
    rep = _report(recs, sr={"items": ["wi-set", "wi-refused", "wi-hidden"]}, brief_items=["wi-brief", "wi-set"])
    assert rep["roles"] == {"wi-set": "acted", "wi-loop-a": "acted", "wi-loop-b": "acted", "wi-from": "acted",
                            "wi-brief": "assigned", "wi-refused": "mentioned", "wi-hidden": "mentioned",
                            "wi-cited": "mentioned", "wi-seen": "mentioned"}
    assert rep["items"] == ["wi-brief", "wi-set", "wi-loop-a", "wi-loop-b", "wi-from", "wi-refused", "wi-hidden",
                            "wi-cited", "wi-seen"]   # the brief's first, then the others worked on, then the cited ones
    assert rep["v"] == 1


def test_the_cut_takes_the_mentioned_first_and_never_a_worked_item():
    cited = " ".join(f"wi-cited-{i}" for i in range(30))
    few = _report([_said(cited)], brief_items=["wi-a", "wi-b"])
    assert len(few["items"]) == 20 and few["items"][:2] == ["wi-a", "wi-b"]
    assert set(few["roles"]) == set(few["items"])
    acts = [r for i in range(25) for r in (_call(i, f"brain item set wi-act-{i} size=S"),
                                           _result(i, _wrote("set", f"wi-act-{i}")))]
    many = _report([*acts, _said(cited)], brief_items=["wi-a"])
    assert many["items"] == ["wi-a", *(f"wi-act-{i}" for i in range(25))]  # past 20: no worked one lost, no cited one


def test_an_earlier_turns_work_stays_and_a_turn_reads_what_it_added(tmp_path, brain_home, monkeypatch):
    """The Stop hook hands build_report the transcript's last 256 KB: a long turn's first commands are read back all
    the same, up to the last report, and what that one kept stays."""
    monkeypatch.setattr(sessionwork, "STEP", 4_000)
    noise = [_result(90 + i, "x" * 1_500, at=LATER) for i in range(20)]
    t = _transcript(tmp_path, C_CLI, _prompt("Go."), _call(1, "brain item set wi-first size=S"),
                    _result(1, _wrote("set", "wi-first")), _said("done"))
    sessions.write_report(C_CLI, _report([], C_CLI, at="2026-11-03T10:30:00Z", brief_items=["wi-brief"]))
    assert sessions.read_report(C_CLI)["roles"] == {"wi-first": "acted", "wi-brief": "assigned"}
    _transcript(tmp_path, C_CLI, _call(2, "brain item set wi-second size=S", at=LATER),
                _result(2, _wrote("set", "wi-second"), at=LATER), *noise)
    read = sessionwork.lines_back(t, "2026-11-03T10:30:00Z")
    assert 4_000 < sum(map(len, read)) and sessionwork.lines_back(t, "", most=4_000) != read  # past the first step
    rep = _report([], C_CLI, at="2026-11-03T13:00:00Z")
    assert rep["roles"] == {"wi-first": "acted", "wi-second": "acted", "wi-brief": "assigned"}


def test_a_short_turn_reads_no_file(brain_home, monkeypatch):
    """The transcript's end, which the Stop hook has read, goes back to the last report: nothing else is opened."""
    sessions.write_report(C_CLI, _report([], brief_items=["wi-brief"], at="2026-11-03T11:00:00Z"))

    def never(session):
        raise AssertionError("the transcript was looked for")
    monkeypatch.setattr(sessionwork.paths, "find_transcript", never)
    recs = [_prompt("Go on."), _call(1, "brain item set wi-a size=S", at=LATER),
            _result(1, _wrote("set", "wi-a"), at=LATER)]
    assert _report(recs, C_CLI, at=LATER)["roles"] == {"wi-a": "acted", "wi-brief": "assigned"}


def test_results_of_calls_made_together_are_all_read():
    """One record holds several results: the write's may not be the first."""
    call = _call(1, "ls")
    call["message"]["content"].append({"type": "tool_use", "id": "c2", "name": "Bash",
                                       "input": {"command": "brain item set wi-aa size=S"}})
    result = _result(1, "a file")
    result["message"]["content"].append({"type": "tool_result", "tool_use_id": "c2", "content": _wrote("set", "wi-aa")})
    lines = [json.dumps(r).encode() for r in (call, result)]
    assert sessionwork.Work().feed_lines(lines).wrote == {"wi-aa": "doing"}
    copy = {"type": "api-request-blob", "message": result["message"]}   # an undated copy of what was sent: not read
    assert sessionwork.Work().feed_lines([json.dumps(r).encode() for r in (call, copy)]).wrote == {}


def test_a_damaged_or_later_report_stops_nobody(app, brain_home):  # noqa: F811
    """A role this engine does not know, an item without one, parts of another shape: the report is read for what it
    says, and the next one is written."""
    _prs(app(CHILD, C_CLI, title="F1 tree"), ("ada/lab", 7, "MERGED"))
    for odd in ({"roles": {"wi-aa": "blessed"}, "items": ["wi-aa", "wi-bb"],
                 "prs": [{"repo": "ada/lab", "number": 7, "items": ["wi-bb"]}]},
                {"roles": ["wi-aa"], "items": [{}], "prs": [{}, {"items": 4}]}, {"items": 3, "prs": ["lab#7"]}):
        rep = {"v": 1, "session": C_CLI, "host_id": CHILD, "at": AT, **odd}
        sessions.report_file(C_CLI).parent.mkdir(parents=True, exist_ok=True)
        sessions.report_file(C_CLI).write_text(json.dumps(rep), encoding="utf-8")
        if odd["prs"] != ["lab#7"]:
            assert sessions.show_lines(sessions.Tree(sessions.app_index()), CHILD)[0] == "F1 tree"
        assert _report([], C_CLI, meta={"host_id": CHILD}, brief_items=["wi-cc"])["roles"]["wi-cc"] == "assigned"
    assert sessionwork.current({"host_id": CHILD, "roles": {"wi-aa": "blessed"}, "items": ["wi-aa", "wi-bb"], "prs": [
        {"repo": "ada/lab", "number": 7, "items": ["wi-bb"]}]})["roles"] == {"wi-bb": "delivered", "wi-aa": "mentioned"}


def test_an_older_report_with_pull_requests_and_no_item_is_read_whole(tmp_path, app, brain_home):  # noqa: F811
    _prs(app(CHILD, C_CLI), ("ada/lab", 7, "MERGED"))
    _transcript(tmp_path, C_CLI, *_opened(1, "gh pr create --title 'Fix (wi-aa)'", 7))
    sessions.write_report(C_CLI, {"v": 1, "session": C_CLI, "at": LATER, "prs": [{"repo": "ada/lab", "number": 7}]})
    rep = _report([], C_CLI, SR, {"host_id": CHILD}, at=LATER)
    assert rep["roles"] == {"wi-aa": "delivered"}
    assert _report([], "s-2")["roles"] == {}   # an engine that knows the roles always writes them: read once


def test_an_older_engines_report_is_read_whole_once(tmp_path, brain_home):
    _transcript(tmp_path, C_CLI, _call(1, "brain item add wi-new --title x"), _result(1, _wrote("add", "wi-new")))
    sessions.write_report(C_CLI, {"v": 1, "session": C_CLI, "at": LATER, "items": ["wi-new", "wi-old"]})
    assert _report([], C_CLI, at=LATER)["roles"] == {"wi-new": "acted"}


# --- delivered: a merged pull request ---

def _prs(app_file, *prs):
    data = json.loads(app_file.read_text(encoding="utf-8"))
    data["prs"] = [{"repo": repo, "prNumber": n, "state": state, "title": "never read"} for repo, n, state in prs]
    app_file.write_text(json.dumps(data), encoding="utf-8")


def test_delivered_is_a_merged_pull_request_the_session_opened(app, brain_home):  # noqa: F811
    f = app(CHILD, C_CLI)
    recs = [*_opened(1, "gh pr create --title 'The tree (wi-titled)' --body 'For wi-brief; wi-follow-up is left.'", 7),
            _said("https://github.com/ada/lab/pull/8 is wi-other's.")]
    sr = {"prs": [*SR["prs"], {"repo": "ada/lab", "number": 8, "actions": ["linked"]}]}
    _prs(f, ("ada/lab", 7, "OPEN"), ("ada/lab", 8, "MERGED"))
    rep = _report(recs, C_CLI, sr, {"host_id": CHILD}, brief_items=["wi-brief"])
    assert rep["prs"][0]["items"] == ["wi-titled"] and "items" not in rep["prs"][1]
    assert rep["roles"] == {"wi-brief": "assigned", "wi-other": "mentioned"}   # open: nothing delivered yet
    sessions.write_report(C_CLI, rep)
    _prs(f, ("ada/lab", 7, "MERGED"), ("ada/lab", 8, "MERGED"))   # merged after the session's last turn
    now = sessions.row(sessions.Tree(sessions.app_index()), CHILD)["report"]
    assert now["roles"] == {"wi-titled": "delivered", "wi-brief": "assigned", "wi-other": "mentioned"}
    assert now["items"][:2] == ["wi-brief", "wi-titled"] and sessions.read_report(C_CLI) == rep   # nothing rewritten
    again = _report([], C_CLI, sr, {"host_id": CHILD}, at=LATER)
    assert again["roles"]["wi-titled"] == "delivered"   # a later turn keeps it


def _delivers(app, recs, state="MERGED", **kw):  # noqa: F811
    """The items the session delivers once its pull request 7 is in ``state``."""
    _prs(app(CHILD, C_CLI), ("ada/lab", 7, state))
    rep = _report(recs, C_CLI, SR, {"host_id": CHILD}, **kw)
    return [i for i, r in rep["roles"].items() if r == "delivered"]


@pytest.mark.parametrize("command", [
    "gh pr create --title 'Fix (wi-aa)' --body 'Left out: wi-follow, filed for later; wi-given-2 waits.'",
    "brain item add wi-follow --title 'Follow-up of wi-other' && gh pr create --title 'Fix (wi-aa)'",
    "sort -t wi-zz f; gh pr create -t 'Fix (wi-aa)'",
    "gh pr create --title 'Fix, spec-compliant, the wi-brain-session-* items (wi-aa)'",
    "gh pr create --body \"left: gh pr create --title 'Later (wi-follow)'\" --title 'Fix (wi-aa)'",
    "gh pr create -t 'Fix (wi-aa)' && gh issue create --title 'Still to do (wi-later)'",
    'gh -R ada/lab pr create --title="Fix (wi-aa)"', "gh pr create `\n  --title 'Fix (wi-aa)'",
    "cat > b.md <<'EOF'\nIt's left: --title 'Later (wi-follow)'\nEOF\ngh pr create --title 'Fix (wi-aa)' --body-file b.md",
    "gh pr create --body \"$(cat <<'EOF'\nLeft: \"wi-follow\" (wi-follow)\nEOF\n)\" --title 'Fix (wi-aa)'",
    "$b = @'\nLeft (wi-follow)\n'@\ngh pr create --body $b --title 'Fix (wi-aa)'",
    "# not: gh pr create --title 'Later (wi-follow)'\ngh pr create --title 'Fix (wi-aa)'",
    "git commit -qm 'The item'\\''s role' && git push -q  # the item's branch\ngh pr create --title 'Fix (wi-aa)' --body-file b.md",
    "URL=$(gh pr create --body-file b.md --title 'Fix (wi-aa)'); echo $URL", "gh pr create --body 'Read a << b' --title 'Fix (wi-aa)'",
    'gh pr create --title "Say \\"not done\\" twice (wi-aa)" --body-file b.md',
    "gh pr create --title 'Fix (wi-aa)' --body-file b.md && gh pr edit --add-label engine",
    "cat > b.md <<'END-BODY'\n<< it's\nEND-BODY\nenv X=1 gh pr create -t'Fix (wi-aa)' -F b.md",
    "gh pr create --body \"Later: \\\"gh pr create --title 'Next (wi-follow)' \\\"\" --title 'Fix (wi-aa)'"])
def test_a_pull_request_delivers_its_own_items_only(app, brain_home, command):  # noqa: F811
    """An item the text files for later, another command's title, a word that looks like an id or a glob: none is
    delivered. (The review of this change: 219 of 405 items named only in a pull request's text were left to do.)"""
    recs = [_call(1, "brain item add wi-follow --title 'Later'; brain item set wi-given-2 status=todo"),
            _result(1, _wrote("add", "wi-follow", "todo") + "\n" + _wrote("set", "wi-given-2", "todo")),
            *_opened(2, command, 7)]
    assert _delivers(app, recs, brief_items=["wi-given-2"]) == ["wi-aa"]


def test_a_pull_requests_text_delivers_nothing(app, brain_home):  # noqa: F811
    """« wi-given comes in the next pull request » names it as « closes wi-given » does: in doubt, not delivered."""
    recs = [_call(1, "brain item close wi-done --evidence x"), _result(1, _wrote("close", "wi-done", "done")),
            *_opened(2, "gh pr create --fill --body 'closes wi-done; wi-given comes in the next pull request'", 7)]
    assert _delivers(app, recs, brief_items=["wi-given"]) == []


@pytest.mark.parametrize("command, status, got", [
    ('brain item close wi-aa \\\n  --pr "lab #7"', "done", ["wi-aa"]),
    ("brain item close wi-aa --outcome 'a; b | c && d' --pr 'lab #7'", "done", ["wi-aa"]),
    ("brain item close wi-aa --pr=lab#7", "done", ["wi-aa"]),
    ('brain item close wi-aa --status dropped --pr "lab #7"', "dropped", []),
    ('brain item close wi-aa; echo --pr "lab #7"', "done", []),
    ("brain item close wi-aa --pr '#7'", "done", ["wi-aa"]), ("brain item close wi-aa --pr '#17'", "done", []),
    ("brain item close wi-aa --pr 'lab #6, #7'", "done", []), ("brain item close wi-aa --pr lab#7 | cat", "done", ["wi-aa"]),
    ("brain item close wi-aa --evidence 'by hand'; git commit -m 'was: brain item close wi-aa --pr lab#7'", "done", []),
    ('brain item close wi-aa --evidence "by hand; the log says \\"close it with --pr lab#7 \\" but no"', "done", []),
    ("uv run brain --project lab item close --pr 'lab #7' wi-aa", "done", ["wi-aa"]),
    ("cd /x && B=~/.local/bin/brain; $B --root $PWD item close wi-aa --pr 'lab #7'", "done", ["wi-aa"]),   # the usual way
    ('R="--root C:/x" && brain $R item close wi-aa --pr "lab #7"', "done", ["wi-aa"]),
    ('"$B" --root "$R" item close wi-aa --pr "lab #7"', "done", ["wi-aa"]),
    ("bash -lc 'cd ~/x && brain item close wi-aa --pr \"lab #7\"'", "done", ["wi-aa"]),
    ("PR='lab #7'; brain item close wi-aa --pr \"$PR\"", "done", ["wi-aa"]),
    ("PR='lab #7'; PR='lab #9'; brain item close wi-aa --pr \"$PR\"", "done", [])])
def test_the_pr_a_close_names(app, brain_home, command, status, got):  # noqa: F811
    recs = [_call(1, command), _result(1, _wrote("close", "wi-aa", status))]
    assert _delivers(app, recs) == got


def test_closes_one_per_line_keep_each_its_own_pull_request(app, brain_home):  # noqa: F811
    """A line's end ends a command: read as one, the second item took the first one's pull request."""
    cmd = "brain item close wi-aa --pr 'lab #9'\nbrain item close wi-bb --pr 'lab #7'\nbrain item close wi-cc --pr 'lab #8'"
    recs = [_call(1, cmd), _result(1, "\n".join(_wrote("close", i, "done") for i in ("wi-aa", "wi-bb", "wi-cc")))]
    assert _report(recs)["work"]["closed"] == {"wi-aa": ["lab#9"], "wi-bb": ["lab#7"], "wi-cc": ["lab#8"]}
    assert _delivers(app, recs) == ["wi-bb"]


@pytest.mark.parametrize("command", ['for i in wi-aa; do brain item close $i --pr "$PR"; done',
                                     'brain item close wi-aa --pr "$PR"', "python close_all.py"])
def test_a_close_that_does_not_say_its_pull_request_delivers_nothing(app, brain_home, command):  # noqa: F811
    """Any merged pull request of the session whose title names the item would have delivered it."""
    recs = [_call(1, command), _result(1, _wrote("close", "wi-aa", "done")), *_opened(2, "gh pr create -t 'On (wi-aa)'", 7)]
    assert _report(recs)["work"]["closed"] == {"wi-aa": ["?"]} and _delivers(app, recs) == []


def test_what_the_session_left_to_do_is_known_to_its_later_turns(app, brain_home):  # noqa: F811
    """The report keeps each write's status: an item put back to todo is not delivered by a later turn's title, nor does it
    stay delivered; done again, it is."""
    f = app(CHILD, C_CLI)
    _prs(f, ("ada/lab", 7, "MERGED"))

    def turn(at, *recs):
        rep = _report(list(recs), C_CLI, SR, {"host_id": CHILD}, at=at)
        sessions.write_report(C_CLI, rep)
        return rep["roles"].get("wi-aa")

    def wrote(i, verb, status, at):
        return _call(i, f"brain item {verb} wi-aa status={status}", at=at), _result(i, _wrote(verb, "wi-aa", status), at=at)
    assert turn("2026-11-03T10:30:00Z", *wrote(1, "set", "todo", AT)) == "acted"
    assert turn("2026-11-03T12:30:00Z", *_opened(2, "gh pr create -t 'Fix (wi-aa)'", 7, at=LATER)) == "acted"
    touched = _call(5, "brain item set wi-aa evidence=x", at=LATER), _result(5, _wrote("set", "wi-aa", "done"), at=LATER)
    assert turn("2026-11-03T12:40:00Z", *touched) == "acted"   # done by somebody else since: a set does not say who
    assert turn("2026-11-03T13:30:00Z", *wrote(3, "set", "done", "2026-11-03T13:00:00Z")) == "delivered"
    assert turn("2026-11-03T14:30:00Z", *wrote(4, "set", "todo", "2026-11-03T14:00:00Z")) == "acted"


def test_a_pull_request_closed_unmerged_delivers_nothing_and_its_last_title_counts(app, brain_home):  # noqa: F811
    create = _opened(1, "gh pr create -t 'Fix (wi-aa)'", 7)
    for state, got in (("CLOSED", []), ("OPEN", []), ("MERGED", ["wi-aa"])):
        assert _delivers(app, create, state) == got
    renamed = [*create, *_opened(2, "gh pr edit 7 --title 'Fix (wi-bb)'", 7, action="edited")]
    assert _delivers(app, renamed) == ["wi-bb"]
    commented = [*create, *_opened(2, "gh pr edit 7 --add-label x", 7, action="edited"),
                 *_opened(3, "gh pr comment 7 --title '(wi-cc)'", 7, action="commented")]
    assert _delivers(app, commented) == ["wi-aa"]


@pytest.mark.parametrize("command", [
    "gh pr edit 7 --title \"$T\"", "gh -R \"ada/lab\" pr edit 7 --title 'First half'", "gh pr edit 7 -t'First half'",
    "gh pr edit 7 --title 'First half' --body-file b.md", "gh pr edit 7 --title 'A (wi-aa)'; gh pr edit 8 --title B",
    "GH=\"/c/Program Files/GitHub CLI/gh.exe\"; \"$GH\" pr edit 7 --title 'First half'",
    "GH=$(command -v gh); \"$GH\" pr edit 7 --title 'First half'"])
def test_a_new_title_ends_the_old_one_even_when_it_is_not_read(app, brain_home, command):  # noqa: F811
    recs = [*_opened(1, "gh pr create -t 'Fix (wi-aa)'", 7), *_opened(2, command, 7, action="edited")]
    assert _delivers(app, recs) == []


@pytest.mark.parametrize("command, got", [
    ("gh api -X PATCH repos/ada/lab/pulls/7 -f title='First half'", []), ("gh api -X PATCH repos/ada/lab/pulls/7 --input b.json", []),
    ("gh api -X PATCH repos/{owner}/{repo}/pulls/7 -f title='First half'", []),
    ("gh api -X PATCH repos/ada/lab/pulls/7 -f title='Both (wi-bb)'", ["wi-bb"]),
    ("gh api -X PATCH repos/ada/lab/pulls/8 -f title='First half'", ["wi-aa"]), ("gh api repos/ada/lab/pulls/7", ["wi-aa"])])
def test_a_title_changed_through_the_api_is_read(app, brain_home, tmp_path, command, got):  # noqa: F811
    _transcript(tmp_path, C_CLI, *_opened(1, "gh pr create -t 'Fix (wi-aa)'", 7), _call(2, command), _result(2, "{}"))
    assert _delivers(app, []) == got


@pytest.mark.parametrize("on_disk", [False, True])
@pytest.mark.parametrize("command, said", [
    ("(brain item set wi-aa status=todo; brain sync) | tail -1", "sync: nothing to write"),
    ("brain item set wi-aa status=todo >/dev/null", ""),
    ("(brain item set wi-aa status=todo; brain item link wi-aa depends_on wi-bb) 2>&1 | tail -1",
     "link: wi-aa -depends_on-> wi-bb; then brain sync and brain check"),
    ("brain item close wi-aa --pr 'lab #7'; brain item set wi-aa status=todo >/dev/null", _wrote("close", "wi-aa", "done")),
    ("for i in wi-aa wi-bb; do brain item set $i status=todo; done | tail -1", _wrote("set", "wi-bb", "todo")),
    ("$PY -m brain item set wi-aa status=todo >/dev/null", ""), ("py -3 -m brain item set wi-aa status=todo >/dev/null", ""),
    ("bash -euo pipefail -c 'brain item set wi-aa status=todo >/dev/null'", ""),
    ("IDS='wi-aa wi-bb'; for i in $IDS; do brain item set $i status=todo; done >/dev/null", ""),
    ("for i in aa bb; do brain item set wi-$i status=todo; done | tail -1", _wrote("set", "wi-bb", "todo")),
    ("for i in wi-{aa,bb}; do brain item set $i status=todo; done >/dev/null", ""),
    ("brain item close --status dropped --evidence x wi-aa | tail -1", "journal line (brain journal add): x"),
    ("python reopen.py", "reopened: " + _wrote("set", "wi-aa", "todo")), ("python reopen.py", "0 " + _wrote("set", "wi-aa", "todo")),
    ("brain item close wi-aa --status dropped --evidence x | tail -1", "journal line (brain journal add): x"),
    ("bash reopen.sh && brain sync && brain check", _wrote("set", "wi-aa", "todo"))])
def test_a_write_whose_proof_is_cut_or_a_scripts_blocks_a_delivery(app, brain_home, tmp_path, command, said, on_disk):  # noqa: F811
    """In doubt never delivered: what the write left is not known, until a later one shows it; read from the records as
    from the transcript, where only the lines that may say something are parsed."""
    recs = [*_opened(1, "gh pr create -t 'Fix (wi-aa)'", 7), _call(2, command), _result(2, said)]
    later = [_call(3, "brain item set wi-aa status=done"), _result(3, _wrote("set", "wi-aa", "done"))]
    _prs(app(CHILD, C_CLI), ("ada/lab", 7, "MERGED"))
    for more, got in (([], "acted"), (later, "delivered")):
        if on_disk:
            _transcript(tmp_path, C_CLI, *(more or recs))
        assert _report([] if on_disk else [*recs, *more], C_CLI, SR, {"host_id": CHILD})["roles"]["wi-aa"] == got


@pytest.mark.parametrize("command", [
    "grep -rn '<<<<<<<' src; brain item set wi-aa status=todo", 'jq . <<< "$x"; brain item set wi-aa status=todo',
    "git commit -qm 'Read a << b' && brain item set wi-aa status=todo",
    "cat > n.md <<'END-MSG'\nit's\nEND-MSG\nbrain item set wi-aa status=todo",
    "git commit -qm 'Don'\\''t cache it' && brain item set wi-aa status=todo && gh pr view 7 --json title -q '.title'",
    "git status -s  # the item's tree\nbrain item set wi-aa status=todo\ngit log -1 --format='%h'",
    'git commit -qm "Fix the tree\n\n#63" && brain item set wi-aa status=todo', "git log 'unclosed; brain item set wi-aa status=todo"])
def test_no_quoting_hides_a_write(app, brain_home, command):  # noqa: F811
    recs = [*_opened(1, "gh pr create -t 'Fix (wi-aa)'", 7), _call(2, command), _result(2, _wrote("set", "wi-aa", "todo"))]
    assert _delivers(app, recs) == [] and _report(recs)["roles"] == {"wi-aa": "acted"}


def test_an_item_closed_with_a_second_pull_request_waits_for_its_merge(app, brain_home):  # noqa: F811
    f = app(CHILD, C_CLI)

    def turn(at, state, *recs):
        _prs(f, ("ada/lab", 7, "MERGED"), ("ada/lab", 8, state))
        sr = {"prs": [*SR["prs"], {"repo": "ada/lab", "number": 8, "actions": ["created"]}]}
        rep = _report(list(recs), C_CLI, sr, {"host_id": CHILD}, at=at)
        sessions.write_report(C_CLI, rep)
        return rep["roles"]["wi-aa"]
    assert turn("2026-11-03T10:30:00Z", "OPEN", *_opened(1, "gh pr create -t 'Fix (wi-aa)'", 7)) == "delivered"
    second = [*_opened(2, "gh pr create -t 'Second half'", 8, at=LATER), _call(3, "brain item close wi-aa --pr 'lab #8'", at=LATER),
              _result(3, _wrote("close", "wi-aa", "done"), at=LATER)]
    assert turn("2026-11-03T12:30:00Z", "OPEN", *second) == "acted"
    assert turn("2026-11-03T12:40:00Z", "CLOSED") == "acted" and turn("2026-11-03T12:50:00Z", "MERGED") == "delivered"


def test_an_add_cut_to_its_last_line_is_read_whatever_holds_the_program():
    cmd = "B=~/.local/bin/brain\n$B item add wi-aa --title x 2>&1 | tail -1\n$B item add wi-bb --title y 2>&1 | tail -1"
    recs = [_call(1, cmd), _result(1, "milestone: ms-a (guessed)\nmilestone: none, and no signal suggests one")]
    assert _report(recs)["work"] == {"wrote": {"wi-aa": "todo", "wi-bb": "todo"}}


def test_a_write_of_another_node_puts_no_item_in_doubt(app, brain_home):  # noqa: F811
    recs = [*_opened(1, "gh pr create -t 'Fix (wi-aa)'", 7),
            _call(2, "brain item set feat-tidy \"props.note=since wi-aa\" 2>&1 | tail -1"), _result(2, "x")]
    assert _delivers(app, recs) == ["wi-aa"]


def test_an_id_the_shell_builds_is_no_item():
    recs = [_call(1, "N=lamp; brain item add wi-demo-$N --title x"),
            _result(1, _wrote("add", "wi-demo-lamp", "todo") + "\nmilestone: ms-demo (guessed)")]
    assert _report(recs)["work"]["wrote"] == {"wi-demo-lamp": "todo"}
    cut = [recs[0], _result(1, "milestone: ms-demo (guessed)")]
    assert _report(cut)["work"] == {}



@pytest.mark.parametrize("title", ['Revert "The new cache (wi-aa)"', "wi-aa: part 1; wi-bb stays to do", "Failing test for wi-aa",
                                   "The cache (wi-aa), its first half", "The cache (after wi-aa)"])
def test_a_title_that_names_an_item_another_way_delivers_nothing(app, brain_home, title):  # noqa: F811
    assert _delivers(app, _opened(1, f"gh pr create --title '{title}'", 7)) == []


def test_a_title_may_end_with_several_items(app, brain_home):  # noqa: F811
    assert _delivers(app, _opened(1, "gh pr create -t 'Two views (wi-aa, wi-bb-2)'", 7)) == ["wi-aa", "wi-bb-2"]


def test_a_later_close_with_another_pull_request_takes_a_delivery_back(app, brain_home):  # noqa: F811
    _prs(app(CHILD, C_CLI), ("ada/lab", 7, "MERGED"))
    sessions.write_report(C_CLI, _report(_opened(1, "gh pr create -t 'A failing test (wi-aa)'", 7), C_CLI, SR,
                                         {"host_id": CHILD}, at="2026-11-03T10:30:00Z"))
    assert sessions.read_report(C_CLI)["roles"] == {"wi-aa": "delivered"}
    close = [_call(2, "brain item close wi-aa --pr 'lab #500'", at=LATER), _result(2, _wrote("close", "wi-aa", "done"), at=LATER)]
    assert _report(close, C_CLI, SR, {"host_id": CHILD}, at=LATER)["roles"] == {"wi-aa": "acted"}


def test_each_write_is_read_with_its_own_arguments(app, brain_home):  # noqa: F811
    """« status=done » of another item, a --pr inside a quoted evidence, a number two pull requests share."""
    title = _opened(9, "gh pr create -t 'Two (wi-aa, wi-bb)'", 7)
    left = [_call(1, "brain item set wi-bb status=todo"), _result(1, _wrote("set", "wi-bb", "todo")),
            _call(2, "brain item set wi-aa status=done; brain item set wi-bb evidence=x"),
            _result(2, _wrote("set", "wi-aa", "done") + "\n" + _wrote("set", "wi-bb", "done"))]
    assert _delivers(app, [*left, *title]) == ["wi-aa"]
    quoted = [_call(1, "brain item close wi-cc --evidence 'by hand, not with --pr lab#7'"),
              _result(1, _wrote("close", "wi-cc", "done"))]
    assert "closed" not in _report(quoted)["work"] and _delivers(app, quoted) == []
    sr = {"prs": [*SR["prs"], {"repo": "ada/docs", "number": 7, "actions": ["created"]}]}
    _prs(app(CHILD, C_CLI), ("ada/lab", 7, "OPEN"), ("ada/docs", 7, "MERGED"))
    two = _report([_call(1, "brain item close wi-aa --pr '#7'"), _result(1, _wrote("close", "wi-aa", "done"))], C_CLI, sr,
                  {"host_id": CHILD})
    assert two["roles"] == {"wi-aa": "acted"}   # lab #7 or docs #7: nothing says


@pytest.mark.parametrize("command", ["$PY tools/reopen.py", "python3.12 reopen.py", "env X=1 python reopen.py", "make reopen",
                                     "timeout 60 ./reopen.sh", "source reopen.sh", "poetry run python reopen.py",
                                     "$t = @'\n" + "x" * 22_000 + "\n'@\nbrain item set wi-aa status=todo"])
def test_a_write_by_any_script_is_seen(app, brain_home, command):  # noqa: F811
    recs = [*_opened(1, "gh pr create -t 'Fix (wi-aa)'", 7), _call(2, command), _result(2, _wrote("set", "wi-aa", "todo"))]
    assert _delivers(app, recs) == [] and _report(recs)["roles"] == {"wi-aa": "acted"}


def test_a_forks_copy_of_its_parents_turns_is_the_parents_work():
    recs = [_call(1, "brain item set wi-aa size=S"), _result(1, _wrote("set", "wi-aa"))]
    copied = [{**r, "forkedFrom": {"sessionId": "s-0", "messageUuid": "u"}} for r in recs]
    assert _report(copied)["roles"] == {} and _report(recs)["roles"] == {"wi-aa": "acted"}


def test_a_long_turns_start_is_read_back_from_the_transcript(tmp_path, brain_home):
    """The records handed over begin after the last report: what the turn did first is only in the transcript."""
    sessions.write_report(C_CLI, _report([], C_CLI, at=AT))
    first = [_call(1, "brain item set wi-aa size=S", at="2026-11-03T10:05:00Z"),
             _result(1, _wrote("set", "wi-aa"), at="2026-11-03T10:05:00Z")]
    _transcript(tmp_path, C_CLI, *first, _said("end"))
    tail = [{**_said("end"), "timestamp": LATER}]
    assert _report(tail, C_CLI, at=LATER)["roles"] == {"wi-aa": "acted"}


def test_an_id_that_looks_like_a_secret_is_no_key(monkeypatch):
    """The report's values are scanned before it is written, its keys are not."""
    from brain import secretscan
    real = secretscan.clean_text
    monkeypatch.setattr(secretscan, "clean_text", lambda t: ("[redacted]", 1) if t == "wi-hidden" else real(t))
    assert _report([_said("wi-hidden and wi-aa")])["roles"] == {"wi-aa": "mentioned"}
    rep = _report([_call(1, "brain item set wi-hidden size=S"), _result(1, _wrote("set", "wi-hidden"))])
    assert rep["roles"] == {} == rep["work"]
    assert sessionwork.Work({"claimed": ["[dropped: matches a secret pattern]"], "wrote": {"a b": ""}}).state() == {}


def test_a_long_command_is_read_in_a_moment():
    """The hook has a minute: a 100 KB command of « gh » words took 59 s."""
    t0 = time.perf_counter()
    for text in ("gh " * 33_000, "brain item close wi-" + "a-" * 50_000, "gh pr create --title " + "\"\\" * 50_000):
        sessionwork.Work().feed_lines([json.dumps(r).encode() for r in (_call(1, text), _result(1, text))])
    assert time.perf_counter() - t0 < 10


def test_an_item_closed_with_the_sessions_own_merged_pr_is_delivered_another_ones_is_not(app, brain_home):  # noqa: F811
    _prs(app(CHILD, C_CLI), ("ada/lab", 7, "MERGED"), ("ada/lab", 9, "MERGED"))
    recs = [_call(1, 'brain item close wi-mine --pr "lab #7"; brain item close wi-childs --pr "lab #9"'),
            _result(1, _wrote("close", "wi-mine", "done") + "\n" + _wrote("close", "wi-childs", "done"))]
    sr = {"prs": [*SR["prs"], {"repo": "ada/lab", "number": 9, "actions": ["linked", "commented"]}]}
    rep = _report(recs, C_CLI, sr, {"host_id": CHILD})
    assert rep["roles"] == {"wi-mine": "delivered", "wi-childs": "acted"}


# --- the readers of `items` ---

def test_the_readers_of_items_still_get_plain_ids(app, brain_home):  # noqa: F811
    """The brief's trap: planviews and the hand-over draft read ``items`` as ids; the roles are a key beside."""
    app(MASTER, M_CLI, title="Ada's coordinator")
    app(CHILD, C_CLI, parent=MASTER, name="f1-tree")
    rep = _report([_call(1, "brain item set wi-a size=S"), _result(1, _wrote("set", "wi-a")), _said("wi-cc next")],
                  C_CLI, brief_items=["wi-b"])
    sessions.write_report(C_CLI, rep)
    assert planviews.sessions_of({"rows": [{"state": "idle", "name": "f1-tree", "report": rep}]}) == {
        "wi-a": "f1-tree", "wi-b": "f1-tree", "wi-cc": "f1-tree"}
    (kid,) = handoverdraft.child_rows(sessions.Tree(sessions.app_index()), MASTER)
    assert kid["items"] == ["wi-b", "wi-a", "wi-cc"]   # the first ones it names are the brief's
    assert all(isinstance(i, str) for i in kid["items"])


# --- in words: brain sessions tree and show ---

def _family(put):
    put(MASTER, M_CLI, title="Ada's coordinator")
    put(CHILD, C_CLI, parent=MASTER, name="f1-tree")
    put(OTHER, O_CLI, parent=CHILD, name="f1-sub", archived=True)
    roles = {"wi-done": "delivered", "wi-a": "acted", "wi-b": "acted", "wi-c": "assigned", "wi-d": "assigned",
             "wi-e": "assigned", "wi-cited": "mentioned"}
    sessions.write_report(C_CLI, {"v": 1, "session": C_CLI, "host_id": CHILD, "name": "f1-tree", "at": AT,
                                  "items": list(roles), "roles": roles, "recap": "Done."})
    sessions.write_report(O_CLI, {"v": 1, "session": O_CLI, "host_id": OTHER, "name": "f1-sub", "at": LATER,
                                  "items": ["wi-done"], "roles": {"wi-done": "acted"}})


def test_the_tree_and_show_say_what_was_worked_on(app, brain_home, capsys):  # noqa: F811
    _family(app)
    assert cli.main(["sessions", "tree", CHILD, "--all"]) == 0
    out = capsys.readouterr().out
    assert ("items wi-done delivered, wi-a acted, wi-b acted, wi-c assigned, wi-d assigned, 1 more worked on, "
            "1 only mentioned") in out and "wi-cited" not in out
    assert cli.main(["sessions", "show", CHILD]) == 0
    out = capsys.readouterr().out
    assert "items assigned: wi-c, wi-d, wi-e" in out and "items only mentioned: 1" in out
    assert cli.main(["sessions", "show", MASTER]) == 0
    out = capsys.readouterr().out
    assert "f1-tree: items wi-done delivered, wi-a acted" in out   # a master lists its children's items
    old = {"items": [f"wi-{i}" for i in range(7)]}
    assert sessions.report_lines(old) == ["    items wi-0, wi-1, wi-2, wi-3, wi-4 …"]   # an older engine's report


def test_the_family_and_an_items_sessions(app, brain_home):  # noqa: F811
    _family(app)
    rows = sessionwork.family(sessions.Tree(sessions.app_index()), MASTER)
    assert [(r["name"], r["item"], r["role"]) for r in rows][-2:] == [("f1-tree", "wi-e", "assigned"),
                                                                     ("f1-sub", "wi-done", "acted")]
    assert "wi-cited" not in {r["item"] for r in rows}
    found = sessionwork.of_item("wi-done")
    assert [(s["name"], s["role"]) for s in found] == [("f1-sub", "acted"), ("f1-tree", "delivered")]  # the last first
    assert [s["role"] for s in sessionwork.of_item("wi-cited")] == ["mentioned"] and sessionwork.of_item("wi-don") == []
    for i in range(9):   # reports of an older engine: they name it, and never push out one that worked on it
        sessions.write_report(f"old{i}", {"v": 1, "session": f"old{i}", "at": LATER, "items": ["wi-done"]})
    lines = sessionwork.item_lines("wi-done", limit=4)
    assert [x.split(":")[0] for x in lines[:4]] == ["acted", "delivered", "named", "named"]
    assert lines[4:] == ["7 more name it (reports that keep no role)"]


def test_reading_back_stays_quick_on_a_large_transcript(tmp_path):
    """A turn reads what it added, not the whole file: 40 MB of earlier turns cost it nothing."""
    f = tmp_path / "big.jsonl"
    old = (json.dumps(_result(1, "y" * 4_000)) + "\n").encode()
    with open(f, "wb") as fh:
        fh.write(old * 10_000)
        fh.write((json.dumps(_call(2, "brain item set wi-x size=S", at=LATER)) + "\n").encode())
    t0 = time.perf_counter()
    lines = sessionwork.lines_back(f, "2026-11-03T11:00:00Z")
    assert sum(map(len, lines)) < 2 * sessionwork.STEP and b"wi-x" in lines[-2]
    assert time.perf_counter() - t0 < 5


@pytest.mark.parametrize("text, keys", [("brain #63, #64", ["brain#63", "brain#64"]), ("Ada/Lab#7", ["lab#7"]), ("", []),
                                        ("https://github.com/ada/lab/pull/12", ["lab#12"])])
def test_a_pull_requests_key(text, keys):
    assert sessionwork.pr_refs(text) == keys


# --- what 12 real sessions showed (figures of the review: 60 items misread, by cause) ---

def test_a_proof_is_read_in_any_command_that_wrote_not_in_a_file_only_read():
    """Nor in a report that quotes one; a here-document first hides what follows it."""
    proof = _wrote("add", "wi-aa", "todo")
    for command, got in (("python fill.py", ["wi-aa"]), ("bash s.sh 2>&1 | tail -5", ["wi-aa"]), ("cat notes.log", []),
                         ("cd /lab && git log -3 | head", []), ("tail -3 /tmp/tasks/b1.output", ["wi-aa"]),
                         ("brain sessions show f1-tree --report", []), ("gh pr view 7 --comments", []),
                         ("uv run brain sessions show f1 --report", []), ("python -m brain sessions show f1 --report", []),
                         ("cat > ids.txt <<EOF\nwi-aa\nEOF\nbrain item add wi-aa --title A", ["wi-aa"]),
                         ("$B item add wi-aa --title A", ["wi-aa"]), ("grep 'item add wi-aa' notes.log", [])):
        assert sessionwork.Work().feed_lines([json.dumps(r).encode() for r in (
            _call(1, command), _result(1, proof))]).wrote == dict.fromkeys(got, "todo"), command


def test_an_add_cut_to_its_last_line_counts_when_every_add_has_its_line():
    adds = "brain item add wi-aa --title A | tail -1; brain item add wi-bb --title B | tail -1"
    line = "milestone: none, and no signal suggests one\n"
    cut = _report([_call(1, adds), _result(1, line * 2)])
    assert cut["roles"] == {"wi-aa": "acted", "wi-bb": "acted"}
    assert cut["work"]["wrote"] == {"wi-aa": "todo", "wi-bb": "todo"}   # as an add leaves them: no title delivers them
    assert _report([_call(1, adds), _result(1, line)])["roles"] == {}   # one of them was refused: which, nothing says


def test_once_the_session_claims_items_the_briefs_others_are_context(brain_home):
    brief = ["wi-context", "wi-aa", "wi-bb"]
    said = "claimed  lab/wi-aa  box/claude-code/ada  until 2026-11-03T16:00:00Z"
    sessions.write_report(C_CLI, _report([], C_CLI, brief_items=brief))
    assert set(sessions.read_report(C_CLI)["roles"].values()) == {"assigned"}
    for recs, got in (([_call(1, "brain claim wi-aa", at=LATER), _result(1, said, at=LATER)], {"wi-aa"}),
                      ([], {"wi-aa"}),   # a later turn keeps the narrowing
                      ([_call(2, "brain claim wi-bb", at=LATER), _result(2, said.replace("aa", "bb"), at=LATER)],
                       {"wi-aa", "wi-bb"})):
        rep = _report(recs, C_CLI, at=LATER, brief_items=brief)
        assert {i for i, r in rep["roles"].items() if r == "assigned"} == got
        assert rep["roles"]["wi-context"] == "mentioned"
        sessions.write_report(C_CLI, rep)


@pytest.mark.parametrize("first", ["wi-other first?", "I start with wi-aa."])
def test_a_brief_read_after_the_first_report_still_assigns(brain_home, first):
    """The budget watch reads the brief at the first tool call: a first turn without one may only mention its items. Only
    a claim narrows a brief, never a role read back."""
    sessions.write_report(C_CLI, _report([_said(first)], C_CLI))
    rep = _report([], C_CLI, at=LATER, brief_items=["wi-aa", "wi-bb"])
    assert [i for i, r in rep["roles"].items() if r == "assigned"] == ["wi-aa", "wi-bb"]


def test_a_title_delivers_nothing_the_session_left_to_do(app, brain_home):  # noqa: F811
    """A records' pull request files an item; a close names another session's; a set on a done item is not its end."""
    for command, said, got in (
            ("brain item add wi-aa --title A", _wrote("add", "wi-aa", "todo"), []),
            ("brain item set wi-aa status=doing", _wrote("set", "wi-aa"), []),
            ("brain item link wi-aa part_of ms-x", "link: wi-aa -part_of-> ms-x; then brain sync", ["wi-aa"]),
            ("brain item close wi-aa --evidence x", _wrote("close", "wi-aa", "done"), ["wi-aa"]),
            ("brain item close wi-aa --pr 'lab #500'", _wrote("close", "wi-aa", "done"), [])):
        recs = [_call(1, command), _result(1, said), *_opened(2, "gh pr create --title 'Records (wi-aa)'", 7)]
        assert _delivers(app, recs) == got, command
    touched = [_call(1, "brain item set wi-aa evidence=x"), _result(1, _wrote("set", "wi-aa", "done")),
               *_opened(2, "gh pr create --title T --body 'wi-aa'", 7)]
    assert _delivers(app, touched) == []


def test_the_graph_proves_what_no_transcript_says():
    nodes = {"wi-aa": {"type": "WorkItem", "status": "done", "props": {"pr": "Ada/lab #7"}},
             "wi-ee": {"type": "WorkItem", "status": "done", "props": {"pr": "lab #6, #7"}},   # half of it another's
             "wi-bb": {"type": "WorkItem", "status": "todo", "props": {"pr": "lab #7"}},
             "wi-cc": {"type": "WorkItem", "status": "done", "props": {"pr": "lab #8"}}, "adr-x": {"type": "ADR"}}
    rep = {"items": ["wi-cc", "wi-dd"], "roles": {"wi-cc": "acted", "wi-dd": "mentioned"}}
    got = sessionwork.with_graph(rep, SR, nodes)
    assert got["roles"] == {"wi-cc": "acted", "wi-aa": "delivered", "wi-dd": "mentioned"}
    assert sessionwork.with_graph(rep, {}, nodes) is rep   # a pull request it did not open
