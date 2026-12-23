"""The public text guard (brain.publictext, wi-brain-owner-name-in-public): a commit's message and a pull request's
text never carry the owner's name, nor another private term, into a public repo; and the owner's formats' fixtures
name invented people only."""

import io
import json
import re
from pathlib import Path

import pytest
from brain import config, guards, public, publictext

from conftest import run_git

FORMATS = Path(__file__).parent / "fixtures" / "formats"
OWNER_FORMATS = ("owner-card", "owner-dossier")
# the owner is only in identity.owner: no list written by hand names them (brain.denylist derives it)
CFG = {"v": 1, "identity": {"owner": "Zebulon"}, "public": {"repos": ["acme/engine"], "deny": {"repos": ["zeb-notes"]}}}


@pytest.fixture
def pub(tmp_path, monkeypatch, make_repo):
    cfg = tmp_path / "their-brain" / config.FILE
    cfg.parent.mkdir()
    cfg.write_text(json.dumps(CFG), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setattr(guards, "gitleaks", lambda repo: None)
    repo = make_repo("engine", {"README.md": "# engine\n"})
    run_git(repo, "remote", "add", "origin", "https://github.com/acme/engine.git")
    return repo


def _refused(repo, command, tool="Bash"):
    p = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(repo)}
    return [reason for g, check, reason, _ in guards.refusals(p) if (g, check) == ("public", "message")]


@pytest.mark.parametrize("command", [
    'git commit -m "The cap, asked by Zebulon"',
    'git commit -am "The cap, asked by Zebulon"',
    'git commit -m"The cap" -m "Zebulon, 2026-11-10"',
    'git commit --message="Zebulon asked"',
    'git commit --mess "Zebulon asked"',
    'git commit -m "The cap" --trailer "Asked-by: Zebulon"',
    "git commit -F - <<'EOF'\nThe cap\n\nZebulon, 2026-11-10\nEOF",
    "git commit -m \"$(cat <<'EOF'\nThe cap\n\nZebulon asked\nEOF\n)\"",
    "cat > msg.txt <<'EOF'\nZebulon asked\nEOF\ngit commit -F msg.txt",
    "bash -c 'git commit -m \"for Zebulon\"'",
    'git merge topic -m "as Zebulon said"',
    'git tag -a v1 -m "Zebulon\'s release"',
    'git notes add -m "Zebulon"',
    'gh pr create --title "For Zebulon" --body x',
    'gh pr create -t x -b "Zebulon asked"',
    'gh pr edit 7 --body "from zeb-notes"',
    'gh pr comment 7 -b "Zebulon says yes"',
    'gh pr merge 7 --merge --subject "Zebulon"',
    'gh issue create --title x --body "Zebulon"',
    'gh release create v1 --notes "Zebulon"',
    "gh pr create -t x --body-file - <<'EOF'\nZebulon asked\nEOF",
])
def test_the_owners_name_in_a_text_a_public_repo_gets_is_refused(pub, command):
    (reason,) = _refused(pub, command)
    assert "acme/engine, a public repo" in reason and "term '" in reason and "Reword it" in reason


def test_a_file_that_holds_the_text_is_read_and_its_line_named(pub, tmp_path):
    (tmp_path / "body.md").write_text("What changes.\n\nZebulon asked.\n", encoding="utf-8")
    (reason,) = _refused(pub, f"gh pr create -t x --body-file {(tmp_path / 'body.md').as_posix()}")
    assert "<text>:3: denied: people term 'Zebulon'" in reason
    (reason,) = _refused(pub, f'git commit -m "$(cat {(tmp_path / "body.md").as_posix()})"')
    assert "git commit refused" in reason


def test_a_stale_file_the_call_rewrites_is_judged_by_what_the_call_writes(pub):
    (pub / "msg.txt").write_text("The cap\n", encoding="utf-8")
    assert _refused(pub, "cat > msg.txt <<'EOF'\nZebulon asked\nEOF\ngit commit -F msg.txt")


@pytest.mark.parametrize("command", [
    'git commit -m "The cap, asked by the owner"',
    "git -C . commit -m ok",                                   # no private term
    'cp /srv/zeb-notes/x . && git commit -m "The cap"',        # a path of the command is no text
    'gh pr create -t x -b y --assignee zebulon',               # an account, not a text
    'gh pr create -R acme/private -t "For Zebulon" -b x',      # another repo, not public
    'gh pr view 7 --json title -q "Zebulon"',                  # a read
    'git log --grep "Zebulon"',
])
def test_what_writes_no_private_text_in_a_public_repo_passes(pub, command):
    assert _refused(pub, command) == []


def test_another_checkout_writes_to_the_public_repo_by_its_name(pub, make_repo):
    lab = make_repo("lab", {"README.md": "# lab\n"})
    run_git(lab, "remote", "add", "origin", "https://github.com/acme/private.git")
    assert _refused(lab, 'git commit -m "for Zebulon"') == []
    assert _refused(lab, 'gh pr comment 7 -R acme/engine -b "for Zebulon"')
    assert _refused(lab, 'gh pr comment 7 --repo https://github.com/acme/engine -b "for Zebulon"')


def test_the_refusal_is_the_owners_to_lift_and_a_brain_without_public_repos_checks_nothing(pub, monkeypatch):
    call = json.dumps({"tool_name": "Bash", "tool_input": {"command": 'git commit -m "for Zebulon"'}, "cwd": str(pub)})
    said = io.StringIO()
    guards.main(io.StringIO(call), said)
    assert '"deny"' in said.getvalue() and "Reword it" in said.getvalue()
    monkeypatch.setenv(guards.ALLOW_ENV, "public:message")
    lifted = io.StringIO()
    guards.main(io.StringIO(call), lifted)
    assert '"deny"' not in lifted.getvalue()
    none = config.Config(None, pub, {"identity": {"owner": "Zebulon"}})
    assert publictext.check([(["git", "commit", "-m", "Zebulon"], str(pub))], cfg=none) is None


def test_more_findings_than_a_refusal_names_are_counted(pub):
    (reason,) = _refused(pub, "git commit -F - <<'EOF'\n" + "Zebulon\n" * 5 + "EOF")
    assert reason.count("denied:") == publictext.SHOWN and "and 2 more" in reason


# --- the owner's formats (wi-brain-owner-format) ---

def test_a_card_or_a_dossier_in_a_public_repo_is_refused_by_its_path():
    rules = public.Rules([], [], [], [], [])
    for path in ("notes/owner/card.yaml", "sub/Notes/owner/dossier/home.yaml"):
        assert public.file_finding(path, rules).what == "the owner's card or dossier"
    for path in ("notes/owners.md", "packages/brain/tests/fixtures/formats/owner-card/v1/older.yaml"):
        assert public.file_finding(path, rules) is None


def test_a_fixture_of_the_owners_formats_that_names_the_owner_is_refused_at_the_commit(pub):
    """The guard covers the fixtures: one written from the owner's own card is refused, the invented one passes."""
    f = pub / "tests" / "fixtures" / "formats" / "owner-card" / "v1" / "older.yaml"
    f.parent.mkdir(parents=True)
    text = (FORMATS / "owner-card" / "v1" / "older.yaml").read_text(encoding="utf-8")
    p = {"tool_name": "Bash", "tool_input": {"command": "git add -A && git commit -m fixtures"}, "cwd": str(pub)}
    f.write_text(text, encoding="utf-8")
    assert [r for g, _, r, _ in guards.refusals(p) if g == "public"] == []
    f.write_text(re.sub(r"(?m)^person: ada$", "person: zebulon", text), encoding="utf-8")
    (reason,) = [r for g, _, r, _ in guards.refusals(p) if g == "public"]
    assert "older.yaml:3: denied: people term 'Zebulon'" in reason


def test_the_owners_formats_and_their_page_name_invented_people_only():
    """What a check without the owner's brain (the CI's) can hold: every person named is the invented owner."""
    files = [f for kind in OWNER_FORMATS for f in sorted((FORMATS / kind).rglob("*.yaml"))]
    files.append(Path(__file__).parents[1] / "docs" / "owner.md")
    assert len(files) == 5
    for f in files:
        for person in re.findall(r"(?m)^\s*person:\s*(\S+)", f.read_text(encoding="utf-8")):
            assert person == "ada", f
