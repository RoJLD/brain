"""A manifest's line ``"src/token.ts": "<sha256>"`` is no secret when the file it names gives that digest; every other
value of the same shape stays refused."""

import hashlib
import json
import shutil

import pytest
from conftest import run_git

from brain import guards

SOURCE = "export const sign = (id) => id;\n"
DIGEST = hashlib.sha256(SOURCE.encode()).hexdigest()
KEY = hashlib.sha256(b"an invented key").hexdigest()   # 64 hex digits that are no file's digest
MANIFEST = "vendor/kit/kit.stamp.json"


@pytest.fixture
def repo(git_repo, monkeypatch):
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setattr(guards, "gitleaks", lambda repo: None)
    return git_repo


def write(repo, files, name="src/token.ts", manifest=MANIFEST):
    f = repo / manifest
    (f.parent / name).parent.mkdir(parents=True, exist_ok=True)
    (f.parent / name).write_bytes(SOURCE.encode())
    f.write_bytes((json.dumps({"stamp_version": 1, "files": files}, indent=2) + "\n").encode())


def staged(repo):
    run_git(repo, "add", "-A")
    return guards.commit_secrets(str(repo), [], False)


@pytest.mark.parametrize("value", [DIGEST, f"sha256-{DIGEST}"])
def test_the_digest_of_a_file_of_the_commit_passes(repo, value):
    write(repo, {"README.md": KEY, "src/token.ts": value})
    assert guards.scan_text(MANIFEST, (repo / MANIFEST).read_text())   # the pattern alone does take it for a secret
    assert staged(repo) == []


def test_it_passes_before_git_add_and_with_commit_a_too(repo):
    write(repo, {"src/token.ts": DIGEST})
    assert guards.commit_secrets(str(repo), ["."], False) == []
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-qm", "kit")
    (repo / "vendor/kit/src/token.ts").write_bytes(b"changed\n")
    write_again = (repo / MANIFEST).read_text().replace(DIGEST, hashlib.sha256(b"changed\n").hexdigest())
    (repo / MANIFEST).write_bytes(write_again.encode())
    assert guards.commit_secrets(str(repo), [], True) == []


@pytest.mark.parametrize("files", [
    {"src/token.ts": KEY},                 # the file is there, the value is not its digest
    {"src/token.ts": DIGEST[:-1] + ("0" if DIGEST[-1] != "0" else "1")},
    {"src/token.ts": DIGEST.upper()},
    {"src/other-token.ts": DIGEST},        # names no file
    {"api_token": KEY},
    {"token": DIGEST},                     # a digest, under a name that is no file
    {"../../../token.ts": DIGEST},         # out of the repo
    {"/src/token.ts": DIGEST},
])
def test_any_other_value_of_that_shape_is_refused(repo, files):
    write(repo, files)
    assert staged(repo) == [f"{MANIFEST}:4 (assignment)"]


def test_a_key_beside_a_true_digest_is_refused(repo):
    write(repo, {"src/token.ts": DIGEST, "client_secret": KEY})
    assert staged(repo) == [f"{MANIFEST}:5 (assignment)"]
    (repo / MANIFEST).write_bytes(f'{{"src/token.ts": "{DIGEST}", "client_secret": "{KEY}"}}\n'.encode())
    assert staged(repo) == [f"{MANIFEST}:1 (assignment)"]   # the whole line must be the digest's


def test_a_key_with_a_shape_of_its_own_is_refused_in_a_manifest(repo):
    fake = "sk-ant-" + "a1B2" * 8
    write(repo, {"src/token.ts": DIGEST, "src/key.ts": fake})
    assert staged(repo) == [f"{MANIFEST}:5 (anthropic-key)"]


def test_the_commits_own_bytes_are_read_not_the_folders(repo):
    write(repo, {"src/token.ts": KEY})
    run_git(repo, "add", "-A")
    write(repo, {"src/token.ts": DIGEST})   # put right in the folder, not in the index
    assert guards.commit_secrets(str(repo), [], False) == [f"{MANIFEST}:4 (assignment)"]


def test_an_ignored_file_proves_nothing(repo):
    write(repo, {"src/token.ts": DIGEST})
    (repo / ".gitignore").write_text("token.ts\n", encoding="utf-8")
    assert guards.commit_secrets(str(repo), ["."], False) == [f"{MANIFEST}:4 (assignment)"]
    assert staged(repo) == [f"{MANIFEST}:4 (assignment)"]


def test_a_strict_folder_waives_nothing(repo):
    write(repo, {"src/token.ts": DIGEST}, manifest="memory/kit.stamp.json")
    assert staged(repo) == ["memory/kit.stamp.json:4 (assignment)"]


def test_lines_counted_two_ways_prove_nothing(repo):
    write(repo, {"src/token.ts": DIGEST})
    text = (repo / MANIFEST).read_text().replace('"files"', '"a\x0cb": 1,\n  "files"')
    (repo / MANIFEST).write_bytes(text.encode())
    assert len(staged(repo)) == 1


def leak(**more):
    return {"File": MANIFEST, "StartLine": 4, "EndLine": 4, "RuleID": "generic-api-key",
            "Match": 'token.ts": "REDACTED"', **more}


@pytest.mark.parametrize("found, kept", [
    ({}, False),
    ({"RuleID": "aws-access-token"}, True),
    ({"StartLine": 5, "EndLine": 5}, True),
    ({"EndLine": 5}, True),
    ({"Match": 'client_secret": "REDACTED"'}, True),   # another line's text: the number is wrong
    ({"Match": None}, True),
])
def test_gitleaks_finding_is_checked_the_same_way(git_repo, found, kept):
    write(git_repo, {"src/token.ts": DIGEST, "client_secret": KEY})
    run_git(git_repo, "add", "-A")
    assert guards._leak_is_digest(str(git_repo), leak(**found)) is not kept


@pytest.mark.skipif(not shutil.which("gitleaks"), reason="gitleaks is not on the PATH")
def test_the_real_gitleaks(git_repo):
    write(git_repo, {"src/token.ts": DIGEST, "client_secret": KEY})
    run_git(git_repo, "add", "-A")
    assert guards.gitleaks(str(git_repo)) == [f"{MANIFEST}:5 (generic-api-key)"]
    write(git_repo, {"src/token.ts": DIGEST})
    run_git(git_repo, "add", "-A")
    assert guards.gitleaks(str(git_repo)) == []
