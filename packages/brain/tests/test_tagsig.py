"""Signed engine releases (wi-brain-release-signing, STD-3; the owner's answers of 2026-11-11): a release tag is
verified with git verify-tag against an allowed_signers file generated from members.yaml's releaser role, the install
goes by the commit the signed tag names, and nothing is refused unless config.json engine.verify_tags is on. The keys
and the tags are made in each test's own temp folder."""

import base64
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from brain import cli, identity, sshsig, tagsig

FIXTURES = Path(__file__).parent / "fixtures"
KEYGEN = shutil.which("ssh-keygen")
KADA, KBOB, KCY, KNEW = (f"ssh-ed25519 {c * 68}" for c in "ABCD")   # schema-valid public halves
needs_ssh = pytest.mark.skipif(not KEYGEN or not shutil.which("git"), reason="ssh-keygen (OpenSSH 8.2+) or git missing")


@pytest.fixture(autouse=True)
def no_owner_git_config(tmp_path, monkeypatch):
    """git here reads none of the owner's config (a global gpg.ssh.program, say), as on a fresh machine."""
    empty = tmp_path / "gitconfig-empty"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@needs_ssh
def test_an_owner_signing_program_does_not_break_the_check(engine, tmp_path, monkeypatch):
    """The owner's git config may name a signing program (an agent's) that cannot verify: git's ssh-keygen verifies."""
    repo, pub, _ = engine
    cfg = tmp_path / "gitconfig-owner"
    cfg.write_text('[gpg "ssh"]\n\tprogram = C:/nonexistent/op-ssh-sign.exe\n', encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    assert tagsig.verify_remote(repo.as_uri(), "v1.0.0", allowed(pub))["status"] == tagsig.VERIFIED


def make_key(folder: Path, name: str = "key") -> tuple[Path, str]:
    """A test's own ed25519 key pair, without a passphrase, in its temp folder: (private file, public line)."""
    key = folder / name
    subprocess.run([KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", f"{name}@test", "-f", str(key)], check=True,
                   capture_output=True, timeout=60)
    key.chmod(0o600)
    return key, key.with_suffix(".pub").read_text(encoding="utf-8").strip()


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.fixture
def engine(tmp_path):
    """An engine repo with v1.0.0 signed by the releaser's key, v1.0.1 signed by another key, v0.9.0 annotated but
    unsigned and v0.8.0 lightweight: (repo, releaser public key, the commit)."""
    keys = tmp_path / "keys"
    keys.mkdir()
    good, good_pub = make_key(keys, "releaser")
    other, _ = make_key(keys, "other")
    repo = tmp_path / "engine"
    repo.mkdir()
    git(repo, "init", "--quiet")
    git(repo, "commit", "--quiet", "--allow-empty", "-m", "release")
    for tag, key in (("v1.0.0", good), ("v1.0.1", other)):
        git(repo, "-c", "gpg.format=ssh", "-c", f"user.signingkey={key.as_posix()}",
            "-c", f"gpg.ssh.program={Path(KEYGEN).as_posix()}", "tag", "-s", tag, "-m", f"brain {tag}")
    git(repo, "tag", "-a", "v0.9.0", "-m", "brain 0.9.0, unsigned")
    git(repo, "tag", "v0.8.0")
    return repo, good_pub, git(repo, "rev-parse", "HEAD")


def allowed(pub: str, person: str = "ada") -> str:
    return tagsig.HEADER + sshsig.allowed_signers({person: [pub]}, tagsig.NAMESPACE)


@pytest.fixture
def brain(tmp_path, monkeypatch):
    root = tmp_path / "brain"
    root.mkdir()
    data = json.loads((FIXTURES / "brain" / "config.json").read_text(encoding="utf-8"))
    (root / "config.json").write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    return root


def members(root: Path, keys: dict[str, list[str]], roles: dict[str, list[str]], extra: list[dict] = ()):
    people = [{"person_id": p, "name": p.title(), "keys": {"signing": [{"key": k} for k in ks]}}
              for p, ks in keys.items()]
    data = {"v": 1, "class": "confidential", "people": people,
            "memberships": [{"person_id": p, "roles": r} for p, r in roles.items()] + list(extra)}
    (root / identity.FILE).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def verify_tags(root: Path, on: bool = True) -> None:
    f = root / "config.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data.setdefault("engine", {"repo": "o/brain", "pin": "v1.0.0"})["verify_tags"] = on
    f.write_text(json.dumps(data), encoding="utf-8")


# --- git verify-tag against the allowed signers ---------------------------------------------------------------------

@needs_ssh
def test_a_tag_signed_by_a_releaser_verifies_and_names_its_commit(engine):
    repo, pub, commit = engine
    v = tagsig.verify_remote(repo.as_uri(), "v1.0.0", allowed(pub))
    assert v["status"] == tagsig.VERIFIED, v["why"]
    assert v["signer"] == "ada" and v["commit"] == commit


@needs_ssh
def test_another_key_an_unsigned_and_a_lightweight_tag_do_not_verify(engine):
    repo, pub, commit = engine
    assert tagsig.verify_remote(repo.as_uri(), "v1.0.1", allowed(pub))["status"] == tagsig.UNKNOWN_KEY
    unsigned = tagsig.verify_remote(repo.as_uri(), "v0.9.0", allowed(pub))
    assert unsigned["status"] == tagsig.UNSIGNED and unsigned["commit"] == commit
    assert tagsig.verify_remote(repo.as_uri(), "v0.8.0", allowed(pub))["status"] == tagsig.UNSIGNED


@needs_ssh
def test_an_older_signed_tag_pushed_under_the_pins_name_does_not_verify(engine):
    """The signature covers the tag object, not the ref's name: v2.0.0 pointed at v1.0.0's signed tag object (an
    account that can push but holds no key, rolling the machines back) is misnamed, never verified
    (wi-brain-install-verify-tag's review)."""
    repo, pub, commit = engine
    git(repo, "update-ref", "refs/tags/v2.0.0", git(repo, "rev-parse", "refs/tags/v1.0.0"))
    v = tagsig.verify_remote(repo.as_uri(), "v2.0.0", allowed(pub))
    assert v["status"] == tagsig.MISNAMED and v["commit"] == commit
    assert "the tag object of v1.0.0, not of v2.0.0" in v["why"]


@needs_ssh
def test_a_decision_signature_namespace_does_not_verify_a_tag(engine):
    repo, pub, _ = engine
    wrong = sshsig.allowed_signers({"ada": [pub]}, sshsig.NAMESPACE)   # brain-decision, not git
    assert tagsig.verify_remote(repo.as_uri(), "v1.0.0", wrong)["status"] == tagsig.UNKNOWN_KEY


@needs_ssh
def test_a_missing_tag_is_unverifiable_and_no_signers_reads_nothing(engine):
    repo, pub, _ = engine
    assert tagsig.verify_remote(repo.as_uri(), "v9.9.9", allowed(pub))["status"] == tagsig.UNVERIFIABLE

    def no_git(*a, **k):
        raise AssertionError("no signers: nothing to fetch")
    assert tagsig.verify_remote(repo.as_uri(), "v1.0.0", tagsig.HEADER, runner=no_git)["status"] == tagsig.NO_SIGNERS


@needs_ssh
def test_no_ssh_keygen_is_unverifiable_not_a_foreign_key(engine, monkeypatch, tmp_path):
    repo, pub, _ = engine
    v = tagsig.verify_remote(repo.as_uri(), "v1.0.0", allowed(pub), program=str(tmp_path / "no-such-ssh-keygen.exe"))
    assert v["status"] == tagsig.UNVERIFIABLE and "could not run" in v["why"], v


def test_git_missing_is_said_not_raised():
    def missing(*a, **k):
        raise FileNotFoundError("git")
    v = tagsig.verify_remote("https://example.invalid/x.git", "v1.0.0", allowed("ssh-ed25519 AAAA k"), runner=missing)
    assert v["status"] == tagsig.UNVERIFIABLE and v["why"].startswith("git init failed")


def test_verify_tag_that_cannot_run_is_unverifiable_not_a_foreign_key():
    """git ran for the fetch, then verify-tag could not run (exit 127 from the runner): never « another key »."""
    def runner(cmd, **kw):
        if "verify-tag" in cmd:
            raise OSError("ssh-keygen vanished")
        if cmd[-3:-1] == ["cat-file", "tag"]:   # the tag object's header: v1.0.0 itself, of a commit
            return subprocess.CompletedProcess(cmd, 0, "object c0ffee\ntype commit\ntag v1.0.0\n\nmsg\n", "")
        out = {"cat-file": "tag\n", "rev-parse": "c0ffee\n"}.get(next((a for a in cmd if a in ("cat-file",
                                                                                               "rev-parse")), ""), "")
        return subprocess.CompletedProcess(cmd, 0, out, "")
    v = tagsig.verify_remote("https://example.invalid/x.git", "v1.0.0", allowed("ssh-ed25519 AAAA k"), runner=runner)
    assert v["status"] == tagsig.UNVERIFIABLE and "could not run" in v["why"], v


# --- the allowed signers, generated from members.yaml's releaser role ---------------------------------------------

def test_the_releasers_are_the_brain_wide_role_with_keys_not_revoked(brain):
    members(brain, {"ada": [KADA + " ada@laptop"], "bob": [KBOB + " bob@x"],
                    "cy": [KCY + " cy@x"]},
            {"ada": ["owner", "releaser"], "bob": ["decider"]},
            extra=[{"person_id": "cy", "project": "demo", "roles": ["releaser"]}])
    text = tagsig.generate(brain)
    assert text == tagsig.HEADER + f'ada namespaces="git" {KADA}\n'   # the key's comment (a machine) left out
    data = yaml.safe_load((brain / identity.FILE).read_text(encoding="utf-8"))
    data["people"][0]["keys"]["signing"][0]["revoked"] = "2026-11-11"
    (brain / identity.FILE).write_text(yaml.safe_dump(data), encoding="utf-8")
    assert tagsig.generate(brain) == ""


def test_no_members_or_no_releaser_gives_nothing(brain):
    assert tagsig.generate(brain) == "" and tagsig.signers(brain) == ("", "")
    members(brain, {"ada": [KADA + " ada@laptop"]}, {"ada": ["owner", "decider"]})
    assert tagsig.generate(brain) == ""
    with pytest.raises(ValueError, match="releaser"):
        tagsig.write(brain)


def test_members_yaml_wins_and_the_file_serves_a_brain_without_it(brain):
    members(brain, {"ada": [KADA + " ada@laptop"]}, {"ada": ["releaser"]})
    text, source = tagsig.signers(brain)
    assert text == tagsig.generate(brain) and "members.yaml" in source
    f = tagsig.write(brain)
    assert f == brain / tagsig.FILE and f.read_text(encoding="utf-8") == text
    revoke_all(brain)   # the key revoked in members.yaml: the stale file trusts nothing more
    assert tagsig.signers(brain) == ("", "")
    f.write_text('# a published file\nrel namespaces="git" ssh-ed25519 AAAApub\n', encoding="utf-8")
    members(brain, {"ada": [KADA]}, {"ada": ["owner", "decider"]})   # a brain that names no releaser of its own
    assert tagsig.signers(brain) == (f.read_text(encoding="utf-8"), str(f))   # reads a published file
    assert tagsig.problems(brain) == []   # and does not call it stale
    (brain / identity.FILE).unlink()   # nor does a brain without members.yaml
    assert tagsig.signers(brain) == (f.read_text(encoding="utf-8"), str(f))


def revoke_all(root: Path) -> None:
    data = yaml.safe_load((root / identity.FILE).read_text(encoding="utf-8"))
    for p in data["people"]:
        for k in p["keys"]["signing"]:
            k["revoked"] = "2026-11-11"
    (root / identity.FILE).write_text(yaml.safe_dump(data), encoding="utf-8")


def test_check_warns_of_a_stale_file_and_of_the_opt_in_without_one(brain):
    members(brain, {"ada": [KADA + " ada@laptop"]}, {"ada": ["releaser"]})
    assert tagsig.problems(brain) == []
    tagsig.write(brain)
    members(brain, {"ada": [KNEW + " ada@laptop"]}, {"ada": ["releaser"]})   # a key rotated
    assert any("not what members.yaml" in p for p in tagsig.problems(brain))
    revoke_all(brain)   # the releaser's last key revoked, the file left
    assert any("no releaser key is left" in p for p in tagsig.problems(brain))
    (brain / tagsig.FILE).unlink()
    verify_tags(brain)
    assert any("verify_tags is on" in p for p in tagsig.problems(brain))
    errors, warnings = identity.check(brain)
    assert errors == [] and any(tagsig.FILE in w for w in warnings)   # a warning, never an error


def test_verify_tags_is_off_by_default_and_an_optional_key(brain):
    from brain import schema

    assert tagsig.required(brain) is False
    verify_tags(brain)
    assert tagsig.required(brain) is True
    data = json.loads((brain / "config.json").read_text(encoding="utf-8"))
    assert schema.check("config", data, "strict")[0] == []
    data["engine"]["verify_tags"] = "yes"
    assert schema.check("config", data, "strict")[0] != []


def test_the_command_prints_and_writes_the_file(brain, capsys):
    members(brain, {"ada": [KADA + " ada@laptop"]}, {"ada": ["releaser"]})
    assert cli.main(["--root", str(brain), "identity", "allowed-signers"]) == 0
    assert capsys.readouterr().out == tagsig.generate(brain)
    assert not (brain / tagsig.FILE).exists()
    assert cli.main(["--root", str(brain), "identity", "allowed-signers", "--write"]) == 0
    assert (brain / tagsig.FILE).read_text(encoding="utf-8") == tagsig.generate(brain)


def test_the_command_writes_to_the_file_named(brain, tmp_path):
    members(brain, {"ada": [KADA]}, {"ada": ["releaser"]})
    out = tmp_path / "export" / "signers"
    out.parent.mkdir()
    assert cli.main(["--root", str(brain), "identity", "allowed-signers", "--write", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == tagsig.generate(brain) and not (brain / tagsig.FILE).exists()


def test_the_command_without_a_releaser_fails(brain, capsys):
    members(brain, {"ada": [KADA + " ada@laptop"]}, {"ada": ["decider"]})
    assert cli.main(["--root", str(brain), "identity", "allowed-signers"]) == 1
    assert "releaser" in capsys.readouterr().err


@needs_ssh
def test_verify_reads_the_brains_signers(brain, engine, monkeypatch):
    repo, pub, commit = engine
    members(brain, {"ada": [pub]}, {"ada": ["owner", "releaser"]})
    monkeypatch.setattr(tagsig, "repo_url", lambda r: repo.as_uri())
    v = tagsig.verify(brain, "o/brain", "v1.0.0")
    assert v["status"] == tagsig.VERIFIED and v["commit"] == commit and "members.yaml" in v["source"]
    assert "signed by ada" in tagsig.line(v, False)
    v = tagsig.verify(brain, "o/brain", "v0.9.0")
    assert "not refused" in tagsig.line(v, False) and "refused: config.json" in tagsig.line(v, True)


def test_installed_commit_reads_pips_direct_url(tmp_path):
    sp = tmp_path / "site-packages"
    d = sp / "research_graph-1.0.0.dist-info"
    d.mkdir(parents=True)
    (d / "direct_url.json").write_text(json.dumps({"url": "https://x", "vcs_info": {"vcs": "git",
                                                                                     "commit_id": "abc"}}),
                                       encoding="utf-8")
    assert tagsig.installed_commit([sp], "research_graph") == "abc"
    assert tagsig.installed_commit([sp], "brain") == ""


# --- the installer's own check (install.ps1's Test-TagSignature), before the brain command exists -------------------

INSTALLER = Path(__file__).resolve().parents[1] / "installer" / "install.ps1"
PS = shutil.which("powershell.exe") or shutil.which("pwsh")   # Windows PowerShell, else PowerShell 7 (Linux)
needs_ps = pytest.mark.skipif(not PS, reason="no PowerShell to run install.ps1")


def ps_verify(url: str, tag: str, allowed_file) -> dict:
    """Run the installer's own Test-TagSignature: its result as a dict."""
    text = INSTALLER.read_text(encoding="utf-8-sig")
    func = re.search(r"^function Test-TagSignature\b.*?^}", text, re.S | re.M).group(0)
    script = (f"$ErrorActionPreference = 'Stop'\n{func}\n"
              f"Test-TagSignature '{url}' '{tag}' '{allowed_file}' | ConvertTo-Json -Compress\n")
    r = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])




@needs_ssh
@needs_ps
def test_the_installer_verifies_as_the_engine_does(engine, tmp_path, monkeypatch):
    repo, pub, commit = engine
    f = tmp_path / tagsig.FILE
    f.write_text(allowed(pub), encoding="utf-8", newline="\n")
    url = repo.as_uri()
    good = ps_verify(url, "v1.0.0", f)
    assert good["status"] == "verified" and good["signer"] == "ada" and good["commit"] == commit
    assert ps_verify(url, "v1.0.1", f)["status"] == "unknown-key"
    assert ps_verify(url, "v0.9.0", f)["status"] == "unsigned"
    assert ps_verify(url, "v0.8.0", f)["status"] == "unsigned"
    assert ps_verify(url, "v9.9.9", f)["status"] == "unverifiable"
    assert ps_verify(url, "v1.0.0", tmp_path / "none")["status"] == "no-signers"
    git(repo, "update-ref", "refs/tags/v2.0.0", git(repo, "rev-parse", "refs/tags/v1.0.0"))   # an older signed tag
    assert ps_verify(url, "v2.0.0", f)["status"] == "misnamed"
    cfg = tmp_path / "gitconfig-owner"   # an owner's signing program that cannot verify: git's ssh-keygen does
    cfg.write_text('[gpg "ssh"]\n\tprogram = C:/nonexistent/op-ssh-sign.exe\n', encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    assert ps_verify(url, "v1.0.0", f)["status"] == "verified"


@needs_ps
def test_the_installer_says_whether_it_runs_from_the_signed_commit(tmp_path):
    """Get-OwnCommit: its own folder's HEAD ('+changes' when a tracked file differs), '' outside git; the step says
    'runs from that commit' when it is the verified one, else a note, never a refusal (wi-brain-install-verify-tag)."""
    text = INSTALLER.read_text(encoding="utf-8-sig")
    func = re.search(r"^function Get-OwnCommit\b.*?^}", text, re.S | re.M).group(0)
    repo = tmp_path / "clone"
    (repo / "packages" / "brain" / "installer").mkdir(parents=True)
    tracked = repo / "packages" / "brain" / "installer" / "install.ps1"
    tracked.write_text("'x'\n", encoding="utf-8")
    git(repo, "init", "--quiet")
    git(repo, "add", "-A")
    git(repo, "commit", "--quiet", "-m", "release")
    head = git(repo, "rev-parse", "HEAD")
    (tmp_path / "copy").mkdir()

    def own(folder: Path) -> str:
        r = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command",
                            f"{func}\n\"[$(Get-OwnCommit '{folder}')]\""], capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()[1:-1]

    (repo / "packages" / "__pycache__").mkdir()   # untracked: no change
    assert own(repo / "packages" / "brain") == head
    tracked.write_text("'changed'\n", encoding="utf-8")
    assert own(repo / "packages" / "brain") == f"{head}+changes"
    assert own(tmp_path / "copy") == ""
    step = text[text.index("if ($sig.status -eq 'verified') {"):text.index("} elseif ($verify_tags) {")]
    assert "$own = Get-OwnCommit $engine_root" in step and "this installer runs from that commit" in step
    assert "throw" not in step


def test_the_installer_refuses_only_under_verify_tags_and_installs_by_the_tag():
    """The command step: not verified -> refused under engine.verify_tags (a throw on -Apply, before the venv), said
    otherwise; pip still installs the tag (brain.skew reads a release by its tag), its commits checked after."""
    text = INSTALLER.read_text(encoding="utf-8-sig")
    assert text.startswith("<#") and INSTALLER.read_bytes().startswith(b"\xef\xbb\xbf")   # PowerShell 5.1 reads UTF-8
    step = text[text.index("if (-not $SkipCommand) {"):text.index("if (Test-Path $venv_python) {")]
    assert "elseif ($verify_tags)" in step and "if ($Apply) { throw" in step
    assert "git+https://github.com/$engine_repo.git@$engine_pin#subdirectory=packages/brain" in text
    assert "$verify_tags = [bool]($config -and $config.engine -and $config.engine.verify_tags -eq $true)" in text
    start = text.index("if ($Apply) { Install-Brain $spec }")
    after = text[start:text.index("# The machine's profile, read", start)]
    assert "foreach ($dist in 'brain', 'research_graph')" in after and "if ($verify_tags) { throw" in after


@needs_ps
def test_the_installer_reads_the_commit_pip_recorded_from_the_engines_repo(tmp_path):
    text = INSTALLER.read_text(encoding="utf-8-sig")
    func = "\n".join(re.search(rf"^function {name}\b.*?^}}", text, re.S | re.M).group(0)
                     for name in ("Get-VenvSites", "Get-InstalledCommit"))
    site = tmp_path / "venv" / "Lib" / "site-packages"
    for dist, repo, commit in (("brain", "ada/engine", "c1"), ("research_graph", "RoJLD/brain", "c2")):
        d = site / f"{dist}-1.0.0.dist-info"
        d.mkdir(parents=True)
        (d / "direct_url.json").write_text(json.dumps({"url": f"https://github.com/{repo}.git",
                                                       "vcs_info": {"commit_id": commit}}), encoding="utf-8")
    script = (f"$windows = $true; $venv = '{tmp_path / 'venv'}'; $engine_repo = 'ada/engine'\n{func}\n"
              "\"[$(Get-InstalledCommit 'brain')][$(Get-InstalledCommit 'research_graph')]\"\n")
    r = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[c1][]"   # research-graph from another repo than engine.repo: not compared


# --- the releasers' keys the engine publishes (allowed_signers at the repo's root, SECURITY.md) ----------------------

ENGINE_ROOT = Path(__file__).resolve().parents[3]
PUBLISHED = ENGINE_ROOT / tagsig.FILE
# The objects of one real release per published key, as a clone of the engine holds them (git cat-file
# tag|commit|tree), byte for byte: {tag: (its object's id, its commit, the fingerprint of the key that signed it)}.
# Should a key leave the published file (rotated, revoked), its tests fail: drop its release here, or take the objects
# of the latest release a key of the file signed instead. A key added brings the first release it signed.
TAGS = FIXTURES / "release-tags"
RELEASES = {
    "v0.12.0": ("b3505bdb2946a1df2d5abe2337882d48a2033343", "41f977d05ec68179d7fa1e378c10559a3a14c9a6",
                "SHA256:cN3wUb2pr3nIc51eO5eeUxvB8wrMf+LVbtvrRmAH1Bs"),
    "v0.12.1": ("78f2dbc0b29474bb28b38fa7a2bee29741c9f3e3", "6401b8aa4081f54c988516fa631059dcc9a6d2bc",
                "SHA256:nPkYdkQuq2+rlLXe/6c5nSZEBkLAeS/7uQr4Z5UqFzs"),
}


def published_keys() -> dict[str, list[str]]:
    """{principal: [public key]} of the published file."""
    keys: dict[str, list[str]] = {}
    for ln in tagsig._lines(PUBLISHED.read_text(encoding="utf-8")):
        principal, _, kind, blob = ln.split(" ")
        keys.setdefault(principal, []).append(f"{kind} {blob}")
    return keys


def fingerprint(key: str) -> str:
    """A public key's fingerprint, as ssh-keygen -l prints it."""
    digest = hashlib.sha256(base64.b64decode(key.split()[1])).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


def object_id(kind: str, data: bytes) -> str:
    """The id git gives an object (sha1 of its header and its bytes)."""
    return hashlib.sha1(f"{kind} {len(data)}\0".encode() + data).hexdigest()


def test_the_published_file_holds_bare_public_keys_valid_for_git_signatures_only():
    """What `brain identity allowed-signers --write` writes, copied as is: its header, then one line per releaser key,
    namespace git only (a tag or a commit: no decision signature verifies with it), the key bare (no comment naming a
    machine)."""
    text = PUBLISHED.read_text(encoding="utf-8")
    assert text.startswith(tagsig.HEADER) and "PRIVATE KEY" not in text and "\r" not in text
    lines = tagsig._lines(text)
    assert lines
    for ln in lines:
        principal, options, kind, blob = ln.split(" ")
        assert options == f'namespaces="{tagsig.NAMESPACE}"' and kind.startswith(("ssh-", "sk-ssh-"))
        raw = base64.b64decode(blob, validate=True)   # a public half: its own type first, then the key
        assert raw[4:4 + int.from_bytes(raw[:4], "big")] == kind.encode()
    assert text == tagsig.HEADER + sshsig.allowed_signers(published_keys(), tagsig.NAMESPACE)


def test_security_md_gives_the_fingerprint_of_every_published_key():
    """SECURITY.md has a stranger compare fingerprints before trusting the file: each key's, as ssh-keygen -l prints
    it, is written there, so a key changed without its page fails here."""
    security = (ENGINE_ROOT / "SECURITY.md").read_text(encoding="utf-8")
    prints = [fingerprint(key) for keys in published_keys().values() for key in keys]
    listed = re.search(r"^```text\n((?:SHA256:\S+\n)+)```$", security, re.M)   # the list to compare, in full
    assert listed and listed.group(1).split() == prints


def test_every_published_key_has_a_real_release_it_signed():
    """The keys the file holds are the ones the releases below are verified with: a key added or removed without a real
    tag of its own fails here."""
    assert sorted(fingerprint(key) for keys in published_keys().values() for key in keys) == sorted(
        print_ for _, _, print_ in RELEASES.values())


def test_an_install_run_from_a_clone_never_reads_the_clones_own_file():
    """The installer takes the current folder for the personal brain when it holds a config.json, and reads
    allowed_signers beside the personal brain's config.json only: the engine's root holds none, so an install run from
    a clone never verifies a tag against the file that tag carries."""
    assert not (ENGINE_ROOT / "config.json").exists()
    text = INSTALLER.read_text(encoding="utf-8-sig")
    assert re.findall(r"Join-Path \S+ 'allowed_signers'", text) == ["Join-Path $repo 'allowed_signers'"]
    assert not re.search(r"(PSScriptRoot|engine_root)[^\n]*allowed_signers", text)


@pytest.fixture(params=RELEASES)
def release(request, tmp_path) -> tuple[str, str, Path]:
    """A repo that serves a real release tag from its objects as is: the tag, its commit without parents and its root
    tree, enough to serve what brain update and the installer fetch (--depth 1 --filter=tree:0): (tag, commit, repo)."""
    name = request.param
    tag_id, commit_id, _ = RELEASES[name]
    tag, commit, tree = ((TAGS / f"{name}.{kind}").read_bytes() for kind in ("tag", "commit", "tree"))
    assert object_id("tag", tag) == tag_id and object_id("commit", commit) == commit_id   # the real objects
    assert tag.split(b"\n")[:3] == [f"object {commit_id}".encode(), b"type commit", f"tag {name}".encode()]
    assert commit.startswith(f"tree {object_id('tree', tree)}\n".encode())
    origin = tmp_path / "origin"
    git(tmp_path, "init", "--quiet", "--object-format=sha1", str(origin))
    for kind, data in (("tree", tree), ("commit", commit), ("tag", tag)):
        done = subprocess.run(["git", "-C", str(origin), "hash-object", "-t", kind, "-w", "--stdin"],
                              input=data, capture_output=True, timeout=60)
        assert done.returncode == 0, done.stderr
    git(origin, "update-ref", f"refs/tags/{name}", tag_id)
    (origin / ".git" / "shallow").write_bytes(f"{commit_id}\n".encode())   # its parents are not here
    git(origin, "config", "uploadpack.allowFilter", "true")   # the tag without its trees
    return name, commit_id, origin


@needs_ssh
def test_a_release_fetched_as_brain_update_fetches_it_verifies_with_the_published_file(release):
    """A stranger's check (SECURITY.md, « Verifying a release »): a real release tag, fetched alone, verifies against
    the published file by brain update's code (git verify-tag) and names its commit."""
    name, commit, repo = release
    v = tagsig.verify_remote(repo.as_uri(), name, PUBLISHED.read_text(encoding="utf-8"))
    assert v["status"] == tagsig.VERIFIED, v["why"]
    assert v["signer"] in published_keys() and v["commit"] == commit


@needs_ssh
def test_a_brain_with_a_copy_of_the_published_file_verifies_a_release(brain, release, monkeypatch):
    """brain update in a brain that names no releaser of its own: the published file copied beside its config.json."""
    name, commit, repo = release
    shutil.copyfile(PUBLISHED, brain / tagsig.FILE)
    monkeypatch.setattr(tagsig, "repo_url", lambda _: repo.as_uri())
    v = tagsig.verify(brain, "RoJLD/brain", name)
    assert v["status"] == tagsig.VERIFIED, v["why"]
    assert Path(v["source"]).resolve() == (brain / tagsig.FILE).resolve() and v["commit"] == commit


@needs_ssh
@pytest.mark.parametrize("name", RELEASES)
def test_ssh_keygen_alone_verifies_a_release_with_the_key_that_signed_it(name, tmp_path):
    """SECURITY.md's other way: the payload before the signature, the signature, ssh-keygen -Y verify -n git. The key
    it names is the one SECURITY.md says signed that release, and the file without that key does not verify it."""
    tag = (TAGS / f"{name}.tag").read_bytes()
    cut = tag.index(b"-----BEGIN SSH SIGNATURE-----\n")
    sig = tmp_path / "tag.sig"
    sig.write_bytes(tag[cut:])
    signed_with = RELEASES[name][2]
    keys = [(principal, key) for principal, held in published_keys().items() for key in held]
    signer = next(principal for principal, key in keys if fingerprint(key) == signed_with)

    def said(allowed_file: Path) -> subprocess.CompletedProcess:
        return subprocess.run([KEYGEN, "-Y", "verify", "-f", str(allowed_file), "-I", signer, "-n", "git", "-s",
                               str(sig)], input=tag[:cut], capture_output=True, timeout=60)
    good = said(PUBLISHED)
    assert good.returncode == 0 and signed_with.encode() in good.stdout, good.stderr
    others = tmp_path / "others"
    others.write_text("".join(f'{principal} namespaces="git" {key}\n' for principal, key in keys
                              if fingerprint(key) != signed_with), encoding="utf-8", newline="\n")
    assert said(others).returncode != 0


@needs_ssh
@needs_ps
def test_the_installer_verifies_a_release_with_the_published_file(release):
    """install.ps1's own check, which a first install runs once the file is copied beside config.json."""
    name, commit, repo = release
    got = ps_verify(repo.as_uri(), name, PUBLISHED)
    assert got["status"] == "verified" and got["commit"] == commit, got["why"]


def test_without_a_file_brain_update_points_at_the_published_one(brain):
    v = tagsig.verify(brain, "o/brain", "v1.0.0")   # no members.yaml, no allowed_signers: nothing fetched
    assert v["status"] == tagsig.NO_SIGNERS and "SECURITY.md" in v["why"]


@needs_ps
def test_without_a_file_the_installer_points_at_the_published_one(tmp_path):
    got = ps_verify((tmp_path / "no-engine").as_uri(), "v1.0.0", tmp_path / "none")
    assert got["status"] == "no-signers" and "SECURITY.md" in got["why"]
