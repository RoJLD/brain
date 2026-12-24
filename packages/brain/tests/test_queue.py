import json
from datetime import date

import pytest
import yaml

from brain import cli, decisions, graph, projects, queue, records

AT = "2026-11-01T09:00:00Z"
TODAY = date(2026, 11, 3)


def _root(store):
    return store.parents[1]


def _graph(store):
    """wi-a <- wi-b <- wi-c -> ms-x (depends_on, part_of); wi-d is done; props that wait on Ada (the owner), or do not."""
    with open(store / "nodes" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write(
            "- {id: wi-a, type: WorkItem, status: todo, title: \"A\"}\n"
            "- {id: wi-b, type: WorkItem, status: todo, title: \"B\",\n"
            "   props: {open: \"Ada (security): rotate the build server's admin password, seen on 2026-11-02\"}}\n"
            "- {id: wi-c, type: WorkItem, status: doing, title: \"C\",\n"
            "   props: {external_blocker: \"the cluster is not available yet (Ada, 2026-10-29)\"}}\n"
            "- {id: wi-d, type: WorkItem, status: done, title: \"D\", props: {open: \"an old question\"}}\n"
            "- {id: wi-own, type: WorkItem, status: todo, title: \"Consult a notary before any share\",\n"
            "   props: {owner: Ada, idea: \"Ada, 2026-11-02\"}}\n"
            "- {id: wi-perm, type: WorkItem, status: todo, title: \"Perm\",\n"
            "   props: {needs: \"Ada's approval to restart Claude Code\"}}\n"
            "- {id: wi-q, type: WorkItem, status: todo, title: \"Q\", props: {open: \"which host first?\"}}\n"
            "- {id: wi-wait, type: WorkItem, status: todo, title: \"Wait\",\n"
            "   props: {waiting: \"ddr-2026-11-01-blocking-one\"}}\n")
    with open(store / "edges" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write("- {from: wi-b, to: wi-a, type: depends_on}\n- {from: wi-c, to: wi-b, type: depends_on}\n"
                 "- {from: wi-c, to: ms-x, type: part_of}\n- {from: wi-d, to: wi-a, type: depends_on}\n")


def _ask(root, title, items, **kw):
    return decisions.ask(root, title=title, question=f"{title}?", options=["Yes: go", "No"], why="simplest", at=AT,
                         items=items, project="demo", **kw)


# --- categories and the rules' lists ---

@pytest.mark.parametrize("text, category", [
    ("rotate the box1 admin password", "keys"),
    ("add an ntfy topic", "keys"),
    ("put the Telegram token in the vault", "keys"),
    ("its recovery key kept offline", "keys"),
    ("gh repo edit RoJLD/x --visibility public", "visibility"),
    ("ask GitHub support to purge the old commits", "accounts"),
    ("Ada's go-ahead for a new scheduled task", "scheduled"),
    ("Register-ScheduledTask -TaskName cycle", "scheduled"),
    ("the GitHub Actions budget", "money"),
    ("arm the testnet", "arming"),
    ("consult a notary", "legal"),
    ("read the exchange's terms of service", "legal"),
    ("powershell -File install.ps1 -Apply", ""),
    ("token-free scripts and key decisions", ""),
    ("docker compose up -d", ""),
])
def test_owner_only_categories(text, category):
    assert queue.owner_only(text) == category


def test_the_rules_lists_are_read_and_covered(tmp_path):
    data = queue.rules()
    assert data["files"] and data["uncovered"] == []
    assert {"a repo's visibility", "keys", "accounts", "anything with money"} <= set(data["terms"])
    text = ("- **Ada's alone**: secrets (never in git, never typed by Claude), arming the fund and live orders,\n"
            "  repository visibility, new scheduled tasks.\n- Ada decides: the logo's colour.\n")
    assert queue._list_terms(text) == ["secrets", "arming the fund", "live orders", "repository visibility",
                                       "new scheduled tasks", "the logo's colour"]
    assert queue._list_terms(text, owner="Bob") == []  # the lists of the owner config.json names, no one else's
    assert queue._list_terms("- The owner decides: the logo's colour.\n", owner="Bob") == ["the logo's colour"]
    proj = projects.for_root(tmp_path)
    (tmp_path / "CLAUDE.md").write_text(text, encoding="utf-8")
    assert queue.rules(proj)["uncovered"] == ["the logo's colour"]


# --- the queue of a project ---

def test_build_sorts_by_what_each_entry_unblocks(store):
    root = _root(store)
    _graph(store)
    _ask(root, "Unblocks A", ["wi-a"])
    _ask(root, "Blocking one", ["wi-c"], blocking=True)
    _ask(root, "Answered", ["wi-a"])
    decisions.answer(root, "answered", ["Yes"], at=AT)
    queue.add(root, kind="action", title="Enter the exchange key", what="in the vault", at=AT, items=["wi-q"])
    data = queue.build(projects.for_root(root), today=TODAY, with_graph=False, transcripts=False)
    got = [(e["id"], e["kind"], e["unblocks"]) for e in data["entries"]]
    assert got == [
        ("ddr-2026-11-01-blocking-one", "decision", 3),  # wi-c, ms-x and wi-wait, whose props name it; band now
        ("ddr-2026-11-01-unblocks-a", "decision", 4),    # then the score: the count, the effort, the age
        ("wi-b:open", "action", 3),
        ("ddr-2026-11-01-enter-the-exchange-key", "action", 1),
        ("wi-perm:needs", "permission", 1),
        ("wi-q:open", "decision", 1),
        ("wi-own:owner", "action", 1)]
    assert data["bands"] == {"now": 1, "week": 0, "later": 6}
    by = {e["id"]: e for e in data["entries"]}
    assert by["ddr-2026-11-01-unblocks-a"]["unblocked"] == ["ms-x", "wi-a", "wi-b", "wi-c"]
    assert by["ddr-2026-11-01-unblocks-a"]["recommended"] == "Yes" and by["ddr-2026-11-01-blocking-one"]["blocking"]
    assert by["wi-b:open"]["category"] == "keys" and by["wi-b:open"]["since"] == "2026-11-02"
    assert by["wi-own:owner"]["category"] == "legal" and by["wi-own:owner"]["age_days"] == 1
    assert "brain queue done ddr-2026-11-01-enter-the-exchange-key" in by[
        "ddr-2026-11-01-enter-the-exchange-key"]["how"]
    assert data["counts"] == {"decision": 3, "action": 3, "permission": 1}
    only = queue.build(projects.for_root(root), kinds=("permission",), today=TODAY, with_graph=False,
                       transcripts=False)
    assert [e["id"] for e in only["entries"]] == ["wi-perm:needs"]
    text = "\n".join(queue.render(data))
    assert "   2.17   4  decision          ddr-2026-11-01-unblocks-a 2 d: Unblocks A -> recommended: Yes" in text
    assert " now (1): blocking" in text and " when you can (6)" in text
    assert "ddr-2026-11-01-blocking-one [blocking]" in text and "action:keys" in text


def test_the_props_entries_read_the_categories_once(store, monkeypatch):
    _graph(store)
    g = queue.load_graph(store)
    want = queue._prop_entries(g, queue.KINDS, TODAY, queue._owner("Ada"))
    reads = []
    real = queue.permissions.default_categories
    monkeypatch.setattr(queue.permissions, "default_categories", lambda: reads.append(1) or real())
    assert queue._prop_entries(g, queue.KINDS, TODAY, queue._owner("Ada")) == want
    assert len(reads) == 1 and {e["id"]: e.get("category") for e in want}["wi-b:open"] == "keys"


def test_spec_questions_and_proposed_specs(store, monkeypatch):
    root = _root(store)
    monkeypatch.setattr(graph, "research_graph_json", lambda *a: {
        "open_questions": [], "blocked_on_owner": [],
        "spec_questions": [{"id": "spec-x", "date": "2026-11-01", "anchor": "docs/x.md#top",
                            "questions": [{"label": "Q2", "question": "Which venue?", "section": "Questions"}]}],
        "proposed_specs": [{"id": "spec-x", "title": "Spec X", "date": "2026-11-01", "anchor": "docs/x.md#top"}]})
    data = queue.build(projects.for_root(root), today=TODAY, transcripts=False)
    by = {e["id"]: e for e in data["entries"]}
    assert by["spec-x:Q2"]["title"] == "Which venue?" and by["spec-x:Q2"]["unblocked"] == ["wi-one"]
    assert by["spec-x:validate"]["kind"] == "decision"
    monkeypatch.setattr(graph, "research_graph_json", lambda *a: None)
    assert queue.build(projects.for_root(root), today=TODAY, transcripts=False)["notes"]
    assert not queue.build(projects.for_root(root), today=TODAY, with_graph=False, transcripts=False)["entries"]


# --- denied tool calls ---

def _call(tid, ts, cwd, name, inp):
    return {"type": "assistant", "timestamp": ts, "sessionId": "s1", "cwd": cwd, "gitBranch": "b",
            "message": {"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def _result(tid, ts, cwd, text, error=True):
    block = {"type": "tool_result", "tool_use_id": tid, "content": text}
    if error:
        block["is_error"] = True
    return {"type": "user", "timestamp": ts, "sessionId": "s1", "cwd": cwd, "gitBranch": "b",
            "message": {"role": "user", "content": [block]}}


CLASSIFIER = ("Permission for this action was denied by the Claude Code auto mode classifier. Reason: "
              "[Self-Modification]. If you have other tasks that don't depend on this action, continue.")
SAFETY = ("Permission for this command was denied by a built-in Claude Code safety check, not by the user. Only a "
          "person may approve such a removal.")


def _transcripts(tmp_path, root, monkeypatch):
    cfg = tmp_path / "claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    wt = str(root / ".claude" / "worktrees" / "one-a1b2c3")
    elsewhere = str(tmp_path / "elsewhere")
    lines = [
        _call("t1", "2026-11-02T10:00:00Z", wt, "Bash", {"command": "powershell -File install.ps1 -Apply"}),
        _result("t1", "2026-11-02T10:00:01Z", wt, CLASSIFIER),
        _call("t2", "2026-11-02T10:01:00Z", wt, "Bash", {"command": "rm -rf $X/venv"}),
        _result("t2", "2026-11-02T10:01:01Z", wt, [{"type": "text", "text": SAFETY}]),
        _call("t3", "2026-11-02T10:02:00Z", wt, "Bash", {"command": "rm -rf $X/venv"}),
        _result("t3", "2026-11-02T10:02:01Z", wt, "", error=False),  # granted: the same call went through
        _call("t4", "2026-11-02T10:03:00Z", wt, "Bash", {"command": "git commit -m x"}),
        _result("t4", "2026-11-02T10:03:01Z", wt, "PreToolUse:Bash hook error: brain-core guard: git commit "
                "message refused"),
        _call("t5", "2026-11-02T10:04:00Z", wt, "Bash", {"command": "gh repo edit --visibility public"}),
        _result("t5", "2026-11-02T10:04:01Z", wt, "Error: " + CLASSIFIER.replace("Self-Modification", "Repo")),
        _call("t6", "2026-11-02T10:05:00Z", wt, "Bash", {"command": "ls"}),
        _result("t6", "2026-11-02T10:05:01Z", wt, "The user doesn't want to proceed with this tool use."),
        _call("t7", "2026-10-01T10:00:00Z", wt, "Bash", {"command": "old"}),
        _result("t7", "2026-10-01T10:00:01Z", wt, CLASSIFIER),
        _call("t8", "2026-11-02T11:00:00Z", elsewhere, "Edit", {"file_path": "C:/Users/x/.claude/settings.json"}),
        _result("t8", "2026-11-02T11:00:01Z", elsewhere, "Permission to use Edit has been denied."),
    ]
    d = cfg / "projects" / "p1"
    d.mkdir(parents=True)
    (d / "s1.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    return cfg


def test_scan_places_denials_and_done_stamps_them(tmp_path, store, monkeypatch, brain_home):
    root = _root(store)
    _graph(store)
    _transcripts(tmp_path, root, monkeypatch)
    ledger = brain_home / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "guards-2026-11.jsonl").write_text(
        json.dumps({"at": "2026-11-02T10:03:00Z", "event": "guard", "guard": "attribution", "decision": "denied",
                    "cwd": str(root)}) + "\n", encoding="utf-8")
    scanned = queue.scan(7, TODAY)
    calls = sorted(d["call"] for d in scanned["denials"])
    assert calls == ["Bash: gh repo edit --visibility public", "Bash: powershell -File install.ps1 -Apply",
                     "Edit: C:/Users/x/.claude/settings.json"]
    proj = projects.for_root(root)
    data = queue.collect([proj], today=TODAY, with_graph=False)
    mine = {e["title"]: e for e in data[0]["entries"] if e["source"] == "denial"}
    install = mine["Bash: powershell -File install.ps1 -Apply"]
    assert install["kind"] == "permission" and install["detail"] == "auto-mode classifier: Self-Modification"
    assert install["unblocked"] == ["wi-one"]  # the worktree one-a1b2c3 is wi-one's
    assert mine["Bash: gh repo edit --visibility public"]["kind"] == "action"
    assert data[0]["guard_refusals"] == 1
    assert [d["project"] for d in data] == [proj.name, queue.OUTSIDE]
    assert data[1]["entries"][0]["detail"] == "permission rule: Edit"
    print(queue.done(root, install["id"], at="2026-11-02T12:00:00Z", note="ran it myself"))
    again = queue.collect([proj], today=TODAY, with_graph=False)
    assert install["id"] not in {e["id"] for e in again[0]["entries"]}
    cfg_file = tmp_path / "claude" / "projects" / "p1" / "s1.jsonl"
    wt = str(root / ".claude" / "worktrees" / "one-a1b2c3")
    with open(cfg_file, "a", encoding="utf-8") as fh:  # denied again after the stamp: back in the queue
        fh.write(json.dumps(_call("t9", "2026-11-02T13:00:00Z", wt, "Bash",
                                  {"command": "powershell -File install.ps1 -Apply"})) + "\n")
        fh.write(json.dumps(_result("t9", "2026-11-02T13:00:01Z", wt, CLASSIFIER)) + "\n")
    back = queue.collect([proj], today=TODAY, with_graph=False)
    assert install["id"] in {e["id"] for e in back[0]["entries"]}
    assert queue.scan(0, date(2026, 11, 30))["denials"] == []


# --- add and done ---

def test_add_and_done_lifecycle(store):
    root = _root(store)
    ddr, out, note = queue.add(root, kind="permission", title="Allow brain resume", what="add Bash(brain resume:*)",
                               at=AT, items=["wi-one"])
    assert ddr["kind"] == "permission" and out.is_file() and not note and "options" not in ddr
    key, _, note = queue.add(root, kind="permission", title="Rotate the API key", what="the exchange's", at=AT)
    assert key["kind"] == "action" and "keys is Ada's alone" in note
    with pytest.raises(queue.QueueError):
        queue.add(root, kind="decision", title="x", what="y", at=AT)
    _ask(root, "A choice", ["wi-one"])
    assert records.check(root) == ([], [])
    board = decisions.view(root, "demo")
    assert "Done: grant a narrow allow rule, or do it once, then `brain queue done ddr-2026-11-01-allow-brain-" \
           "resume`" in board and "Done: do it, then `brain queue done ddr-2026-11-01-rotate-the-api-key`" in board
    assert "(permission: brain queue done ID)" in "\n".join(decisions.render_pending(
        decisions.pending(projects.for_root(root), with_graph=False)))
    records.write_graph(root, store)  # a DDR without options or recommendation has its graph node
    nodes = {n["id"]: n for n in yaml.safe_load(
        (store / "nodes" / "_generated_records.yaml").read_text(encoding="utf-8"))}
    assert nodes["ddr-2026-11-01-allow-brain-resume"]["props"] == {"kind": "permission"}
    msg = queue.done(root, "allow-brain", at="2026-11-02T10:00:00Z", note="allow rule in acme #60")
    assert "answered (done: allow rule in acme #60)" in msg
    _, d = decisions.find(root, "allow-brain")
    assert d["status"] == "answered" and d["answer"]["other"] == "done: allow rule in acme #60"
    with pytest.raises(queue.QueueError, match="is a decision"):
        queue.done(root, "a-choice", at=AT)
    with pytest.raises(queue.QueueError, match="brain item set wi-b open="):
        queue.done(root, "wi-b:open", at=AT)


def _two_projects(tmp_path, store, monkeypatch, names=("alpha", "beta")):
    """alpha (the conftest's store) and beta (an empty store of the same schema), both registered: two stores
    of one registry, no id shared between them yet."""
    one = _root(store)
    two = tmp_path / "second"
    (two / "notes" / "graph" / "nodes").mkdir(parents=True)
    (two / "notes" / "graph" / "edges").mkdir()
    (two / "notes" / "graph" / "schema.yaml").write_bytes((store / "schema.yaml").read_bytes())
    (two / "notes" / "graph" / "edges.yaml").write_text("", encoding="utf-8")
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"{names[0]}: {{root: {one.as_posix()}}}\n{names[1]}: {{root: {two.as_posix()}}}\n",
                   encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setattr(graph, "research_graph_json", lambda *a: None)
    return one, two


def _phone(tmp_path, monkeypatch, root, notify_entry=None):
    """The project ``demo`` at ``root``, its errors sent to a fake phone; the messages it got."""
    from brain import notify
    from test_notify import ENV, Fake
    entry = {"root": root.as_posix(), **({"notify": notify_entry} if notify_entry else {})}
    (tmp_path / "phone.yaml").write_text(yaml.safe_dump({"demo": entry}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "phone.yaml"))
    monkeypatch.delenv("BRAIN_NOTIFY", raising=False)
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    fake = Fake()
    monkeypatch.setattr(notify, "_post_json", fake.post)
    return fake.posts


NTFY = {"channels": {"ntfy": {"type": "ntfy", "server": "https://ntfy.sh", "topic_env": "T_TOPIC"}},
        "levels": {"error": ["ntfy"]}}


def test_queue_add_blocking_rings_once_queued(tmp_path, store, monkeypatch, capsys):
    posts = _phone(tmp_path, monkeypatch, _root(store), NTFY)
    add = ["--project", "demo", "queue", "add", "--at", AT, "--what", "by hand", "--title"]
    assert cli.main([*add, "Plug the disk", "--kind", "action", "--blocking", "--dry-run"]) == 0
    assert "notify demo error: dry run: nothing sent" in capsys.readouterr().out and posts == []
    assert cli.main([*add, "Plug the disk", "--kind", "action", "--blocking"]) == 0
    out = capsys.readouterr().out
    assert "queued ddr-2026-11-01-demo-plug-the-disk (action" in out and "notify demo error: delivered" in out
    assert posts[0][1]["title"] == "[demo error] Action needed: Plug the disk"
    assert "brain queue done ddr-2026-11-01-demo-plug-the-disk" in posts[0][1]["message"]
    assert cli.main([*add, "Allow the build", "--kind", "permission", "--blocking"]) == 0
    assert posts[1][1]["title"] == "[demo error] Permission needed: Allow the build"
    assert cli.main([*add, "Rotate the admin password", "--kind", "permission", "--blocking"]) == 0
    assert posts[2][1]["title"] == "[demo error] Action needed: Rotate the admin password"   # as it was written
    assert cli.main([*add, "Sweep the desk", "--kind", "action"]) == 0   # not blocking: read at the terminal
    assert len(posts) == 3


def test_queue_add_blocking_is_silent_without_a_channel_and_queued_when_the_send_breaks(tmp_path, store, monkeypatch,
                                                                                       capsys):
    from brain import notify
    posts = _phone(tmp_path, monkeypatch, _root(store))
    add = ["--project", "demo", "queue", "add", "--at", AT, "--what", "by hand", "--kind", "action", "--blocking",
           "--title"]
    assert cli.main([*add, "Plug the disk"]) == 0 and posts == []
    assert "nothing to send (no channel at this level)" in capsys.readouterr().out
    monkeypatch.setattr(notify, "config", lambda *a, **k: 1 / 0)
    assert cli.main([*add, "Plug the cable"]) == 0
    out = capsys.readouterr().out
    assert "queued ddr-2026-11-01-demo-plug-the-cable" in out and "notify: not sent: ZeroDivisionError" in out


def test_two_projects_asking_the_same_command_on_one_day_get_two_ids(tmp_path, store, monkeypatch, capsys):
    """wi-brain-guard-ddr-id-scope: two projects' « install.ps1 -Apply » asked on one day got one id, and
    the registry's check went red. The id brain queue add derives now carries the project: unique across the
    registry, on both paths the guard's hint and its ledger ref give (--title, and --guard through the same door)."""
    one, two = _two_projects(tmp_path, store, monkeypatch)
    ask = ["queue", "add", "--kind", "action", "--title", "Ada's alone (install): install.ps1 -Apply",
           "--what", r".\install.ps1 -Apply", "--at", AT]
    assert cli.main(["--project", "alpha"] + ask) == 0
    assert cli.main(["--project", "beta"] + ask) == 0
    out = capsys.readouterr().out
    ids = {"ddr-2026-11-01-alpha-ada-s-alone-install-install-ps1-apply",
           "ddr-2026-11-01-beta-ada-s-alone-install-install-ps1-apply"}
    assert all(f"queued {i} " in out for i in ids)
    assert (one / "records" / "ddr" / f"{sorted(ids)[0]}.yaml").is_file()
    assert (two / "records" / "ddr" / f"{sorted(ids)[1]}.yaml").is_file()
    for root in (one, two):
        assert records.check(root) == ([], [])
        records.write_graph(root, root / "notes" / "graph")
    shared = projects.collisions(list(projects.load().values()))
    assert shared["stores"] == 2 and shared["collisions"] == []   # the registry's check stays green

    # one project, the same title twice on one day: still one id there (the store refuses the second, as before)
    with pytest.raises(SystemExit, match="exists"):
        cli.main(["--project", "beta"] + ask)
    # the scope is written even when the title starts with it (« Beta: rotate » and « rotate » stay two ids); an
    # explicit --slug is kept as given; no scope: the id of before
    assert queue.ddr_id(AT, title="Beta: rotate", scope="beta") == "ddr-2026-11-01-beta-beta-rotate"
    assert queue.ddr_id(AT, title="rotate", scope="beta") == "ddr-2026-11-01-beta-rotate"
    assert queue.ddr_id(AT, slug="installer", title="x", scope="beta") == "ddr-2026-11-01-installer"
    assert queue.ddr_id(AT, title="Apply it") == "ddr-2026-11-01-apply-it"
    # a project named « entry » (actions.slug's word for an empty slug) is scoped like any other
    assert queue.ddr_id(AT, title="foo", scope="entry") == "ddr-2026-11-01-entry-foo"


def test_a_name_that_starts_another_adds_a_short_hash(tmp_path, store, monkeypatch, capsys):
    """alpha and alpha-lab: « alpha » asking « Lab: rotate the key » and « alpha-lab » asking « rotate the key » would
    both read alpha-lab-rotate-the-key; each of the two names, being ambiguous, carries a short hash of itself, so
    their ids never meet, and a name with no such neighbour (beta) keeps its plain scope."""
    one, two = _two_projects(tmp_path, store, monkeypatch, names=("alpha", "alpha-lab"))
    base = ["queue", "add", "--kind", "action", "--what", "by hand", "--at", AT, "--title"]
    assert cli.main(["--project", "alpha"] + base + ["Lab: rotate the key"]) == 0
    assert cli.main(["--project", "alpha-lab"] + base + ["rotate the key"]) == 0
    out = capsys.readouterr().out
    reg = projects.load()
    a, b = (queue.id_scope(reg[n], reg[n].root, reg) for n in ("alpha", "alpha-lab"))
    assert a.startswith("alpha-") and len(a) == len("alpha-") + 6 and b.startswith("alpha-lab-")
    assert f"queued ddr-2026-11-01-{a}-lab-rotate-the-key " in out
    assert f"queued ddr-2026-11-01-{b}-rotate-the-key " in out
    for root in (one, two):
        records.write_graph(root, root / "notes" / "graph")
    assert projects.collisions(list(reg.values()))["collisions"] == []
    assert queue.id_scope(reg["alpha"], one, ["alpha", "beta"]) == "alpha"


def test_a_folder_outside_the_registry_scopes_its_ids_by_a_hash_of_its_path(tmp_path, monkeypatch):
    """Two folders of one name outside the registry: the name alone would be ambiguous, a short hash of each folder's
    path tells them apart, and it is the same each time for one folder."""
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "no-projects.yaml"))
    a, b = tmp_path / "x" / "app", tmp_path / "y" / "app"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    sa, sb = (queue.id_scope(projects.for_root(p), p) for p in (a, b))
    assert sa != sb and sa.startswith("app-") and sb.startswith("app-") and len(sa) == len("app-") + 6
    assert queue.id_scope(projects.for_root(a), a) == sa
    assert queue.ddr_id(AT, title="Apply it", scope=sa) == f"ddr-2026-11-01-{sa}-apply-it"


def test_cli_queue(tmp_path, monkeypatch, store, capsys):
    root = _root(store)
    _graph(store)
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"demo: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setattr(graph, "research_graph_json", lambda *a: None)
    base = ["--project", "demo", "queue"]
    assert cli.main(base + ["add", "--kind", "permission", "--title", "Apply the installer", "--what",
                            "install.ps1 -Apply", "--item", "wi-a", "--at", AT]) == 0
    assert (root / "notes" / "decision_queue.md").is_file()
    capsys.readouterr()
    assert cli.main(base + ["--json", "--no-graph"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["entries"][0]["id"] == "ddr-2026-11-01-demo-apply-the-installer"   # the project's: unique across
    assert data["entries"][0]["unblocks"] == 4                                      # the registry
    assert cli.main(["queue", "--project", "demo", "--kind", "permission"]) == 0
    out = capsys.readouterr().out
    assert "demo (" in out and "2 waiting on Ada: 0 decision(s), 0 action(s), 2 permission(s)" in out
    assert "note: research_graph pending did not run" not in out  # --kind permission: no spec questions asked
    assert cli.main(base + ["done", "apply-the", "--note", "ran it"]) == 0
    assert cli.main(base + ["done", "wi-b:open"]) == 1
    assert cli.main(["queue", "--all", "--no-graph"]) == 0
    out = capsys.readouterr().out
    assert "all: 4 waiting on Ada in 1 of 1 group(s)" in out and out.count("a decision: brain decision") == 1


# --- the sessions' unanswered questions (wi-brain-queue-session-asks) ---

def _asking_transcript(tmp_path, monkeypatch, cwd, name="s2", ask="Je lance la v1 ?"):
    cfg = tmp_path / "claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    d = cfg / "projects" / "p2"
    d.mkdir(parents=True, exist_ok=True)
    recs = [{"type": "user", "turnOrigin": "human", "timestamp": "2026-11-02T09:00:00Z", "cwd": cwd,
             "message": {"content": "build it"}},
            {"type": "assistant", "timestamp": "2026-11-02T10:00:00Z", "cwd": cwd, "message": {"content": [
                {"type": "tool_use", "id": "w1", "name": "mcp__ccd_turn__wrap_up",
                 "input": {"recap": "Designed.", "ask": ask}}]}}]
    (d / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")


def test_a_sessions_unanswered_question_is_a_decision_until_done(tmp_path, store, monkeypatch):
    root = _root(store)
    _graph(store)
    _asking_transcript(tmp_path, monkeypatch, str(root / ".claude" / "worktrees" / "one-a1b2c3"))
    _asking_transcript(tmp_path, monkeypatch, str(tmp_path / "elsewhere"), name="s3", ask="Rotate the API key?")
    proj = projects.for_root(root)
    data = queue.collect([proj], today=TODAY, with_graph=False)
    [e] = [e for e in data[0]["entries"] if e["source"] == "session"]
    assert e["id"].startswith("ask-") and e["kind"] == "decision" and e["title"] == "Je lance la v1 ?"
    assert e["unblocked"] == ["wi-one"] and e["sessions"] == ["s2"] and "brain queue done" in e["how"]
    assert e["detail"] == "its wrap-up's question, live session s2"
    [other] = [x for x in data[1]["entries"] if x["source"] == "session"]   # outside every project
    assert data[1]["project"] == queue.OUTSIDE and other["kind"] == "action"   # a key: the owner's alone
    assert any(e["id"] in line for line in queue.render(data[0]))
    print(queue.done(root, e["id"], at="2026-11-02T12:00:00Z"))
    again = queue.collect([proj], today=TODAY, with_graph=False)
    assert e["id"] not in {x["id"] for x in again[0]["entries"]}


def test_brain_next_names_the_sessions_waiting(tmp_path, monkeypatch):
    from brain.commands import next as next_cmd
    assert next_cmd.asks_lines([], "Ada") == []
    rows = [{"id": "ask-1", "session": "s2abcdef", "at": "2026-11-02T10:00:00Z", "text": "Go?", "archived": True,
             "title": "New app"}]
    assert next_cmd.asks_lines(rows, "Ada") == [
        "Sessions waiting on Ada's answer (1, last 7 d; brain queue lists them):",
        "  ask-1 2026-11-02 New app (archived): Go?"]


# --- the scan's cost: what it reads once, what it does not parse ---

@pytest.mark.parametrize("data", [
    b"", b"\n", b"x", b'"is_error":true', b'a\n"is_error":true\nb', b'"is_error":true "is_error": true\n\n',
    b'one\r\n"is_error": true\rstill one\nnot\n"tool_use" "is_error":true', b'\n\n"tool_use"\n"tool_use"',
])
def test_lines_with_gives_the_lines_a_line_by_line_reading_keeps(data):
    import io
    needles = (b'"is_error":true', b'"is_error": true', b'"tool_use"')
    for some in (needles[:2], needles[2:], needles):
        want = [raw for raw in io.BytesIO(data) if any(n in raw for n in some)]
        assert queue._lines_with(data, some) == want


def test_every_marker_starts_with_the_head_searched_first():
    assert queue._MARKERS and all(m.startswith(queue._MARKER_HEAD) for m in queue._MARKERS)


def test_a_transcript_without_a_marker_is_not_parsed_and_the_guard_mark_is_read_once(tmp_path, store, monkeypatch):
    root = _root(store)
    _graph(store)
    cfg = _transcripts(tmp_path, root, monkeypatch)
    plain = [_result(f"e{k}", "2026-11-02T10:00:00Z", str(root), "Exit code 1") for k in range(3)]
    for k in range(3):   # failed calls, no denial among them
        (cfg / "projects" / "p1" / f"plain{k}.jsonl").write_text(
            "".join(json.dumps(x) + "\n" for x in plain), encoding="utf-8")

    class NoParse:
        dumps = staticmethod(json.dumps)

        @staticmethod
        def loads(_):
            raise AssertionError("a transcript without a marker was parsed")
    with monkeypatch.context() as m:
        m.setattr(queue, "json", NoParse)
        assert queue._scan_file(cfg / "projects" / "p1" / "plain0.jsonl", "2026-10-27", "x guard:") == []
    marks = []
    real = queue.guard_mark
    monkeypatch.setattr(queue, "guard_mark", lambda: marks.append(1) or real())
    calls = sorted(d["call"] for d in queue.scan(7, TODAY)["denials"])
    assert len(marks) == 1   # once a scan, not once a transcript
    assert calls == ["Bash: gh repo edit --visibility public", "Bash: powershell -File install.ps1 -Apply",
                     "Edit: C:/Users/x/.claude/settings.json"]


def test_session_states_reads_the_names_it_is_given(tmp_path, monkeypatch):
    from brain import tidy
    monkeypatch.setattr(tidy, "app_state", lambda: tidy.AppState(seen=True))
    base = tmp_path / "projects"
    (base / "p").mkdir(parents=True)
    (base / "p" / "on-disk.jsonl").write_text("", encoding="utf-8")
    listed = queue.session_states(base)
    assert listed("on-disk") == "live" and listed("other") == "gone"
    given = queue.session_states(base, names={"other"})   # scan's own listing: not listed again
    assert given("other") == "live" and given("on-disk") == "gone"


def test_a_collect_reads_each_projects_ddrs_once(tmp_path, store, monkeypatch):
    root = _root(store)
    _graph(store)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    _ask(root, "Pick a host", ["wi-a"])
    reads = []
    real = decisions.load
    monkeypatch.setattr(queue.decisions, "load", lambda r: reads.append(str(r)) or real(r))
    data = queue.collect([projects.for_root(root)], today=TODAY, with_graph=False)
    assert reads == [str(root)]   # its entries, the refusals they carry, and collect's: one read
    assert [e["title"] for e in data[0]["entries"] if e["source"] == "ddr"] == ["Pick a host"]
    reads.clear()
    queue.build(projects.for_root(root), today=TODAY, with_graph=False)
    assert reads == [str(root)]


def test_a_placer_primed_asks_git_once_a_folder_with_the_same_answers(tmp_path, store, monkeypatch):
    root = _root(store)
    away = tmp_path / "away"
    away.mkdir()
    asked = []
    real = queue.paths.main_checkout
    monkeypatch.setattr(queue.paths, "main_checkout", lambda d: asked.append(str(d)) or real(d))
    proj = projects.for_root(root)
    folders = [str(away), str(root / "sub"), "", str(tmp_path / "gone-wt-x")]
    plain = queue.Placer([proj])
    want = [plain(f) for f in folders]
    primed = queue.Placer([proj])
    asked.clear()
    primed.prime(folders + [str(away)])
    assert sorted(asked) == ["", str(away)]   # only the folders no root holds and that exist ("": the current one)
    assert [primed(f) for f in folders] == want and sorted(asked) == ["", str(away)]   # asked once, side by side
    assert queue._folders({"denials": [{"cwds": ["a", "b"]}, {"cwds": []}], "expired": [{"cwds": ["c"]}],
                           "asks": [{"cwd": "d"}], "guards": [{"cwd": None}], "unacked": [{"cwd": "e"}]}) == \
        ["a", "c", "d", "", "e"]
