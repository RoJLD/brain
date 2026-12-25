"""No agent session decrypts (threat T05, wi-brain-no-agent-decrypt-test): every command that decrypts a sealed file
or reads a stored secret is a gesture of the owner-only registry (brain.gestures, marked ``decrypts``), refused by the
guard to a session's tool call whatever guards.owner_strict says, through every wrapper the owner guard reads, with
guard.sh's pre-filter starting Python for each; brain's own refuse themselves in an agent's session too. Every brain
vault command is classified here, so one added that decrypts fails until it is listed. The tests run as owner Ada."""

import json

import pytest
from test_gestures import AGENT, PERMISSIONS, spellings
from test_guards import _needs_python, bash, pwsh

from brain import cli, gestures, guards

DECRYPTING = [g for g in gestures.GESTURES if g.decrypts]
# brain vault's commands: those that decrypt (with the flags that make them), and why the others do not
VAULT_DECRYPTS = {"vault open": "", "vault drill": "", "vault reseal": "--apply"}
VAULT_DOES_NOT = {
    "vault status": "reads the public facts and the state files",
    "vault seal": "seals to public keys: sealing needs no secret",
    "vault canary": "opens only the nonce it has just sealed, never a sealed store",
    "vault recipient add": "declares a public key; refuses a private one",
    "vault recipient remove": "edits config.json's public recipients",
    "vault device init": "creates a key into the keystore, prints its public half (an owner's gesture: keys)",
    "vault device forget-previous": "deletes a key (an owner's gesture: keys)",
}
# (the decrypting gesture's name, the ways a session runs it)
OTHERS = {
    "age -d": ["age -d -i key.txt secrets.age", "age --decrypt -o out.txt f.age", "rage -d f.age",
               "'C:\\Tools\\age.exe' -d f.age", "sudo age -d f.age", "bash -c 'age -d f.age'", "ssh box age -d f.age"],
    "gpg -d": ["gpg -d vault.gpg", "gpg --decrypt -o out f.gpg", "gpg2 --decr f.gpg", "gpg --batch --decrypt f",
               '"C:\\Program Files\\GnuPG\\bin\\gpg.exe" -d f.gpg', "cmd /c gpg -d f.gpg",
               "gpg --homedir /tmp/copy -d f.gpg"],
    "gpg --decrypt-files": ["gpg --decrypt-files a.gpg b.gpg"],
    "sops -d": ["sops -d secrets.yaml", "sops --decrypt secrets.yaml", "timeout 5 sops -d s.yaml"],
    "sops decrypt": ["sops decrypt secrets.yaml"],
    "sops exec-env": ["sops exec-env secrets.yaml 'env'"],
    "sops exec-file": ["sops exec-file secrets.yaml 'cat {}'"],
    "secret-tool lookup": ["secret-tool lookup service brain"],
    "secret-tool search": ["secret-tool search --all service brain"],
    "systemd-creds decrypt": [
        "systemd-creds --user decrypt --name=device ~/.brain/vault/creds/device.cred -",
        "sudo systemd-creds decrypt f.cred", "/usr/bin/systemd-creds --user --name=x decrypt f"],
    "security find-generic-password -w": ["security find-generic-password -s brain -w"],
    "security find-internet-password -w": ["security find-internet-password -s host -g"],
    "get-secret": ["Get-Secret -Name token -AsPlainText", "'Microsoft.PowerShell.SecretManagement\\Get-Secret' x"],
    "get-storedcredential": ["Get-StoredCredential -Target brain"],
}
READS = ["age -e -r age1abc f", "age-keygen -y key.txt", "gpg --verify f.sig", "gpg --list-keys", "gpg -e -r x f",
         "sops -e f.yaml", "sops --encrypt f.yaml",
         "systemd-creds has-tpm2", "systemd-creds --version", "systemd-creds --user encrypt --name=x - f.cred",
         "security find-generic-password -s brain", "echo gpg -d f", "git commit -m 'age -d is refused'",
         "grep -rn 'sops decrypt' docs/", "brain vault status", "brain vault canary", "brain vault reseal"]


@pytest.fixture
def owner(tmp_path, monkeypatch):
    """Ada's permissions.yaml and config.json, guards.owner_strict left unset (off): T05 holds without it."""
    monkeypatch.setenv("BRAIN_PERMISSIONS", str(PERMISSIONS))
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "no-projects.yaml"))
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    for var in gestures.AGENT_ENV:
        monkeypatch.delenv(var, raising=False)
    cfg = tmp_path / "ada-config.json"
    cfg.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    work = tmp_path / "work"
    work.mkdir()
    return work


def test_the_registry_lists_every_decrypting_command():
    names = {g.name for g in DECRYPTING}
    assert {f"brain {w} {f}".strip() for w, f in VAULT_DECRYPTS.items()} <= names
    assert "brain blob get" in names
    assert set(OTHERS) <= names | {"gpg --decrypt-files"}
    for g in DECRYPTING:   # refused always, as a key's gesture the owner can queue, a floor gesture of the catalogue
        assert g.guard == "always" and g.category == "keys", g.name
        a = next(a for a in gestures.CATALOGUE if g.name in a.commands)
        assert a.floor == "keys" and a.ceiling == "manual", (g.name, a.id)


def test_every_vault_command_is_classified():
    """brain vault's subcommands, read from the real parser: each one decrypts (and is in the registry) or says why
    not. A new one fails here until it is classified."""
    def leaves(parser, path):
        subs = [a for a in parser._actions if a.__class__.__name__ == "_SubParsersAction"]
        if not subs:
            return [" ".join(path)]
        return [leaf for name, p in subs[0].choices.items() for leaf in leaves(p, (*path, name))]
    top = next(a for a in cli.build_parser()._actions if a.__class__.__name__ == "_SubParsersAction")
    found = set(leaves(top.choices["vault"], ("vault",)))
    assert found == set(VAULT_DECRYPTS) | set(VAULT_DOES_NOT)
    assert not set(VAULT_DECRYPTS) & set(VAULT_DOES_NOT)


@pytest.mark.parametrize("g", [g for g in DECRYPTING if g.program == "brain"], ids=lambda g: g.name)
def test_the_guard_refuses_brain_s_decrypting_gestures_without_owner_strict(owner, g):
    for command in spellings(g):
        reason = bash(owner, command)
        assert reason and "keys is Ada's alone" in reason, command
        assert "brain queue add --kind action --guard guard-" in reason, command   # the owner can queue it
    assert pwsh(owner, f"brain.exe {' '.join((*g.words, *g.flags[:1]))}")


@pytest.mark.parametrize("name", list(OTHERS))
def test_the_guard_refuses_each_decrypting_program(owner, name):
    for command in OTHERS[name]:
        reason = bash(owner, command)
        assert reason and "keys is Ada's alone" in reason and "refused" in reason, command
    assert pwsh(owner, OTHERS[name][0]), name


def test_reads_and_mentions_pass(owner):
    assert [c for c in READS if bash(owner, c) is not None] == []


def test_the_prefilter_starts_python_for_each_decrypting_command():
    commands = [c for cs in OTHERS.values() for c in cs]
    commands += [s for g in DECRYPTING if g.program == "brain" for s in spellings(g)]
    assert [c for c, needs in zip(commands, _needs_python(commands), strict=True) if not needs] == []


@pytest.mark.parametrize("argv", [["vault", "open", "f.age"], ["vault", "drill", "recovery"],
                                  ["vault", "reseal", "--apply"], ["vault", "reseal", "--identity", "-"]])
def test_brain_s_own_decrypting_commands_refuse_an_agent_session(owner, tmp_path, monkeypatch, capsys, argv):
    """Past the hook (a script, a wrapper it does not see) the command refuses itself: exit 2, before any key is read."""
    for var, value in AGENT.items():
        monkeypatch.setenv(var, value)
    assert cli.main(["--root", str(tmp_path), *argv]) == 2
    assert "not in an agent session" in capsys.readouterr().err


def test_the_override_of_keys_is_the_owner_s_alone(owner, monkeypatch):
    """BRAIN_GUARD_ALLOW lives in Claude Code's own environment, which a command cannot set: a session that sets it
    for later sessions is refused, and the guard reads only the hook's environment."""
    assert "the guards' override is Ada's" in bash(owner, "setx BRAIN_GUARD_ALLOW owner")
    monkeypatch.setenv(guards.ALLOW_ENV, "owner:keys")   # the owner's own lift, in Claude Code's environment
    assert bash(owner, "age -d f.age") is None
