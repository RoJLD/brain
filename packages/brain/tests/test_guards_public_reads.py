"""What the guards read of a commit and of a pull request's text for a public repo: the ignored files a forced add
stages, the private graph and the private repos in a text of gh, a push from the Monitor tool; and the gitleaks run
an unchanged index saves. Invented names."""

import json
import types

import pytest
import test_private_text_push
import test_privatecopy
import test_public_private_side as side
import test_publictext
from conftest import run_git
from test_guards import FAKE_KEY

from brain import config, guards, public, publictext

pub, copies, push_ada, graph = test_publictext.pub, test_privatecopy.ada, test_private_text_push.ada, side.ada


def _judge(repo, command, tool="Bash"):
    p = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(repo)}
    return [(g, check) for g, check, _, _ in guards.refusals(p)]


@pytest.mark.parametrize("add, read", [
    ("git add -f local.txt", True), ("git add --force .", True), ("git add -vf local.txt", True),
    ("git stage --forc -- local.txt", True), ("git add -Af", True),
    ("git add local.txt", False), ("git add -A", False), ("git add -uf", False), ("git add -f other.txt", False),
])
def test_the_ignored_files_a_forced_add_stages_are_read(pub, add, read):
    (pub / ".gitignore").write_text("local.txt\n", encoding="utf-8")
    run_git(pub, "add", ".gitignore")
    (pub / "local.txt").write_text("by Zebulon\n", encoding="utf-8")
    assert _judge(pub, f"{add} && git commit -m x") == ([("public", "commit")] if read else [])
    (pub / "local.txt").write_text(f"{FAKE_KEY}\n", encoding="utf-8")
    assert _judge(pub, f"{add} && git commit -m x") == ([("secrets", "secrets")] if read else [])
    (pub / "local.txt").write_text("<<<<<<< a\nx\n=======\ny\n>>>>>>> b\n", encoding="utf-8")
    assert bool(_judge(pub, f"{add} && git commit -m x")) is read


def test_a_text_of_gh_is_held_to_the_private_graph_but_for_its_contract_line(graph):
    brain, engine = graph
    cfg = config.load()
    cfg = config.Config(cfg.file, cfg.root, {**cfg.data, "public": {**cfg.data["public"], "message_guard": True}})

    def said(command, powershell=False):
        return publictext.check([], powershell, command, cfg=cfg, cwd=str(engine)) or ""
    line = f"Contract: queue v2 {side.ADR}"
    assert said(f'gh pr create -t x -b "{line}"') == "" == said(f'gh pr create -t x -b "Done.\n{line}"')
    assert said(f'gh pr create -t x -b "Done.`n{line}"', True) == ""
    assert side.ADR in said(f'gh pr edit 7 -b "see {side.ADR}"') and side.ADR in said(f'gh pr comment 7 -b "{side.TITLE}"')
    assert side.ADR in said(f'git commit -m "{line}"')   # a commit's message has no such line
    records = brain.parent / "records"
    run_git(brain, "worktree", "add", "-q", "-b", "records", str(records))
    side._write(records, f"notes/decisions/{side.DRAFT}.md",
                "---\nformat: 1\nkind: adr\nat: 2026-12-11T09:00:00Z\n---\n\n## 2026-12-11 — The orchard keeps its "
                "own ladder\n\nWhy.\n")
    title = "Now the orchard keeps its own ladder"
    cfg.data["public"]["derive"] = []   # the project's name alone would refuse it
    assert side.DRAFT in said(f'gh pr create -t "{title}" -b y')


def test_a_passage_of_a_private_repo_in_a_text_of_gh_is_refused_before_it_is_sent(copies, make_repo):
    copies.write(public={"message_guard": True, "derive": []})
    text = test_privatecopy.SENTENCE

    def said(command, cwd=copies.engine):
        return publictext.check([], False, command, cwd=str(cwd)) or ""
    refused = said(f"gh pr create -t x --body-file - <<'EOF'\nIntro.\n\n{text}\nEOF")
    assert "<text>:3: copied" in refused and "orchard" in refused and "before it is written" in refused
    assert said("gh pr create -t x -b 'A body of its own words, long enough to be read as one passage here.'") == ""
    elsewhere = make_repo("lab", {"a.md": "x\n"})   # -R names the repo: its own checkout is found, or none is needed
    assert "copied" in said(f"gh pr comment 7 -R acme/engine -b '{text}'", elsewhere)
    assert "copied" in said(f"gh pr comment 7 -R acme/engine -b '{text}'", copies.brain)
    make_repo.commit(copies.engine, {"docs/a.md": text + "\n"})
    run_git(copies.engine, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert said(f"gh pr create -t x -b '{text}'") == ""   # published there already


def test_what_dash_runs_and_bash_does_not_is_read_too(pub):
    command = "echo \"${M:-it's}\"; git commit -m 'for Zebulon'; echo '{}'"
    assert _judge(pub, command) == [("public", "message")]
    assert _judge(pub, command.replace("Zebulon", "them")) == []


def test_a_message_after_a_heredoc_in_a_default_is_read(pub):
    command = "BODY=\"${BODY:-$(cat <<'EOF'\nIt's fixed.\nEOF\n)}\"\ngit commit -m 'for Zebulon'\necho 'done'"
    assert _judge(pub, command) == [("public", "message")]


def test_the_advice_on_private_text_reads_a_push_of_the_monitor_tool(push_ada, make_repo):
    make_repo.commit(push_ada, {"docs/new.md": f"{test_private_text_push.RULE}\n"})
    p = {"tool_name": "Monitor", "tool_input": {"command": "git push origin main", "description": "a push"},
         "cwd": str(push_ada)}
    note = guards.private_text_note(p)
    assert note and "docs/new.md:1" in note
    assert guards.private_text_note({**p, "tool_name": "Read"}) is None


def test_gitleaks_is_not_started_for_an_index_that_is_heads(git_repo, monkeypatch, tmp_path):
    runs = []
    real = guards._run

    def run(argv, cwd, **kw):
        if argv[0] != "leaks":
            return real(argv, cwd, **kw)
        runs.append(argv)
        report = argv[argv.index("--report-path") + 1]
        with open(report, "w", encoding="utf-8") as fh:
            json.dump([{"File": "a.txt", "StartLine": 1, "RuleID": "x"}], fh)
        return types.SimpleNamespace(returncode=1)
    monkeypatch.setattr(guards, "_run", run)
    monkeypatch.setattr(guards.shutil, "which", lambda name: "leaks")
    (git_repo / "a.txt").write_text("x\n", encoding="utf-8")
    assert guards.gitleaks(str(git_repo)) == [] and runs == []   # nothing staged
    run_git(git_repo, "add", "a.txt")
    assert guards.gitleaks(str(git_repo)) == ["a.txt:1 (x)"] and len(runs) == 1
    assert guards.gitleaks(str(tmp_path / "gone")) or runs   # git does not say: gitleaks is asked


def test_public_names_no_checkout_to_compare_with(copies):
    """A public repo that is not on this machine: its text is compared all the same, nothing being published here."""
    from brain import privatecopy
    cfg = config.load()
    row = privatecopy.Passage("<text>", ((1, test_privatecopy.SENTENCE),))
    found, _ = public.copied([row], public.rules(cfg), cfg, "acme/else", None, "origin")
    assert [f.check for f in found] == ["copied"]
