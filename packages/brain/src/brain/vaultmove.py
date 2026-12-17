"""The move of every key of the vault to post-quantum, in one sitting of the owner's (wi-brain-vault-pq-recipients).

age refuses classic and post-quantum keys in one file, and seals nothing twice here: so the keys change together, or
every seal stops. ``brain vault reseal --pq`` prints the plan (it reads only, in any session); ``--apply`` runs it, in
the owner's own terminal, in this order, each step skipped when it is done already:

1. **this machine's device key**: a post-quantum one in the keystore, the classic one kept beside it
   (``brain.vault.device_init``, a rotation);
2. **the other holders' keys**: each other machine runs step 1 on itself and prints its public key, given here as
   ``--key NAME=age1pq1...`` (a person's and a hardware key too). While one is missing the run stops here, and nothing
   else has changed;
3. **the paper recovery key**: made by the owner with ``age-keygen -pq``, written on paper, then typed from that paper,
   hidden: its public half is computed from what was typed, so a miscopied paper never becomes a recipient;
4. **the proof, then the declaration**: a random value is sealed to all the new keys at once and opened with the two
   held here; only then does config.json take every new key, in one atomic write: it never holds a mix;
5. **the canary and the recovery key's drill**, then **every sealed file and app secret** of this machine sealed again
   (brain.rotation, brain.appsecrets), each old copy replaced only once the new one opened.

Nothing here deletes a key: ``brain vault device forget-previous`` does, once config.json is merged and nothing waits.
The state is the keystore's, device.json's and config.json's own: a run cut anywhere is finished by running it again
(the paper key is asked again when its step was not over). No key is printed, logged or written.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

from . import appsecrets, config, rotation, vault
from .msgseal import post_quantum
from .vault import VaultError

APPLY = f"{vault.PQ_MOVE} --apply"
PAPER = ("  In another terminal of yours (offline if you can): age-keygen -pq\n"
         "  Write its AGE-SECRET-KEY-PQ-1... line on paper, twice, then clear and close that terminal.\n"
         "  Now type that line here from the paper, not from the screen: it proves the paper. Nothing shows.")
DONE, TODO, WAITS = "done", "to do", "waits"


def parse_keys(specs: list[str] | None) -> dict[str, str]:
    """``--key NAME=age1pq1...``, repeated: the public keys the other holders made."""
    out: dict[str, str] = {}
    for s in specs or []:
        name, sep, key = s.partition("=")
        name, key = name.strip(), key.strip()
        if vault.private_material(s):
            raise VaultError("--key holds a private key: only a public key (age1pq1...) goes there; treat that key as "
                             "exposed")
        if not sep or not name or not vault.AGE_KEY.match(key) or not post_quantum(key):
            raise VaultError(f"--key {name or '?'}: NAME=age1pq1..., a post-quantum public key")
        if out.get(name, key) != key:
            raise VaultError(f"--key {name}: given twice with two keys")
        out[name] = key
    return out


class Move:
    """What the move finds on this machine, and what is left of it. Building it refuses what the move cannot do, before
    anything is touched."""

    def __init__(self, cfg: config.Config, keys: dict[str, str] | None = None,
                 found: dict[str, vault.Adapter] | None = None):
        self.cfg, self.keys = cfg, dict(keys or {})
        self.found = found if found is not None else vault.adapters()
        self.recs, errors = vault.recipients(cfg)
        if errors:
            raise VaultError("; ".join(errors))
        if not cfg.file or not self.recs:
            raise VaultError("config.json declares no recipient: nothing to move (a first key of age 1.3 or later is "
                             "post-quantum with age-keygen -pq)")
        self._age()
        self.dev = self._device()
        self._given()

    def _age(self) -> None:
        self.ad = self.found.get("age")
        no_age = [n for n, r in self.recs.items() if not r.age]
        if no_age or vault._block(self.cfg).get("adapter") == "gpg":
            raise VaultError("post-quantum keys are age's, and this vault " + (
                f"has no age key for {', '.join(no_age)}: give them one, or take them out first" if no_age
                else "seals with gpg (config.json vault.adapter)"))
        if self.ad is None or not self.ad.found():
            raise VaultError(f"age {vault.NOT_ON_PATH}")
        v = self.ad.version()
        if v is not None and v < vault.PQ_AGE:
            raise VaultError(f"age {vault._dotted(v)} knows no post-quantum key: install age "
                             f"{vault._dotted(vault.PQ_AGE)} or later on this machine first")

    def _device(self) -> dict:
        vault._refuse_newer_device()
        dev = vault.device()
        rec = self.recs.get(dev.get("name", ""))
        if not dev.get("public") or rec is None or rec.kind != "device":
            raise VaultError("this machine holds no device key config.json declares: run the move on a machine that does "
                             "(brain vault status)")
        if dev.get("adapter") != "age":
            raise VaultError(f"this machine's device key is {dev.get('adapter')}'s, not age's: make it an age key first")
        if post_quantum(rec.age) and rec.age != dev["public"]:
            raise VaultError(f"config.json declares a post-quantum key for {rec.name} that is not this machine's: pull "
                             "it, or declare this machine's own (brain vault status prints the line)")
        if not post_quantum(dev["public"]):
            if dev.get("previous"):
                raise VaultError(f"the last rotation of {rec.name} is not finished: end it first (brain vault status)")
            if rec.age != dev["public"]:
                raise VaultError(f"config.json does not declare this machine's key for {rec.name}: pull it, or declare "
                                 "it first (brain vault status prints the line)")
        return dev

    def _given(self) -> None:
        held = {self.dev["public"]: self.dev["name"], **{r.age: n for n, r in self.recs.items()}}
        for n, key in self.keys.items():
            if held.setdefault(key, n) != n:
                raise VaultError(f"--key {n}: {held[key]} already holds this key: each recipient is a key of its own")
            r = self.recs.get(n)
            if r is None:
                raise VaultError(f"--key {n}: config.json declares no such recipient")
            if r.kind == "recovery":
                raise VaultError(f"--key {n}: a recovery key is typed from its paper, never given")
            if n == self.dev["name"]:
                raise VaultError(f"--key {n}: this machine makes its own key")
            if post_quantum(r.age) and r.age != key:
                raise VaultError(f"--key {n}: config.json already declares another post-quantum key for it")

    # what is left
    def others(self) -> list[str]:
        """The other holders whose post-quantum key is neither declared nor given."""
        return [n for n, r in self.recs.items() if n != self.dev["name"] and r.kind != "recovery"
                and not post_quantum(r.age) and n not in self.keys]

    def papers(self) -> list[str]:
        return [n for n, r in self.recs.items() if r.kind == "recovery" and not post_quantum(r.age)]

    def declared(self) -> bool:
        return all(post_quantum(r.age) for r in self.recs.values())

    def undrilled(self) -> list[str]:
        st = vault.load_state()
        return [n for n, r in self.recs.items() if r.kind == "recovery"
                and not vault.drilled_at(st, n, r.fingerprint(self.cfg.root))]

    def canary_left(self) -> bool:
        st = vault.load_state()
        for n, r in self.recs.items():
            c = vault.proven_canary(st, n, r.fingerprint(self.cfg.root))
            if c.get("error") or not c.get("sealed_at") or (n == self.dev["name"] and not c.get("opened_at")):
                return True
        return False

    def sealed(self) -> list[str]:
        """What this machine keeps sealed, as the re-seal names it: every file before the declaration, then those that
        still wait."""
        if self.declared():
            return [Path(p["file"]).name for p in rotation.stale_seals(self.cfg)] + \
                [f"secret {n}" for n in appsecrets.status(self.cfg)["reseal"]]
        return [f.name for f, _ in rotation.sealed_files()] + \
            [f"secret {appsecrets._name_of(f)}" for _, f in appsecrets._files(self.cfg)]


def _print(key: str) -> str:
    """A key's fingerprint, as brain vault status shows it: what the owner compares between two machines."""
    return vault.Recipient("", "", key).fingerprint(Path())


def _count(names: list[str]) -> str:
    return f"{len(names)} ({', '.join(names[:4])}{', ...' if len(names) > 4 else ''})"


def plan(cfg: config.Config, keys: dict[str, str] | None = None,
         found: dict[str, vault.Adapter] | None = None) -> list[tuple[str, str]]:
    """The steps in order, each (``done``, ``to do`` or ``waits``, what): reads only, opens nothing."""
    m = Move(cfg, keys, found)
    me, others, papers, declared = m.dev["name"], m.others(), m.papers(), m.declared()
    out = [(DONE if post_quantum(m.dev["public"]) else TODO,
            f"this machine's device key ({me}): a post-quantum one in the keystore, the classic one kept beside it")]
    if len(m.recs) > 1 + sum(1 for r in m.recs.values() if r.kind == "recovery"):
        out.append((WAITS if others else DONE, "the other holders' keys" + (
            f": {', '.join(others)} (each machine: {APPLY} there prints its public key; then --key NAME=age1pq1... here)"
            if others else "")))
    out.append((TODO if papers else DONE, "the paper recovery key" + (
        f" ({', '.join(papers)}): you make it (age-keygen -pq), write it on paper, then type it here from the paper"
        if papers else "")))
    out.append((DONE if declared else TODO, "config.json declares every new key at once, after a trial seal opened with "
                                            "them"))
    drills = m.undrilled() if declared else ["recovery"]
    out.append((TODO if not declared or drills or m.canary_left() else DONE,
                "the canary sealed to the new keys, and the recovery key's drill"))
    left = m.sealed()
    out.append((TODO if left else DONE, "every sealed file and app secret sealed again, the old copy kept until the new "
                                        "one opened" + (f": {_count(left)}" if left else "")))
    prev = bool(m.dev.get("previous"))
    out.append((TODO if prev or not declared else DONE,
                "yours, last: config.json merged and pulled, then brain vault device forget-previous"))
    return out


def render(steps: list[tuple[str, str]]) -> list[str]:
    return [f"  {i}. [{state}] {what}" for i, (state, what) in enumerate(steps, 1)]


def apply(cfg: config.Config, keys: dict[str, str] | None = None, found: dict[str, vault.Adapter] | None = None,
          read=None, now: datetime | None = None, say=print) -> bool:
    """Run what is left of the move on this machine; True when everything here is sealed to the new keys, False when it
    waits on another holder's key or a file could not be sealed again (said; run it again). The owner's terminal only:
    it makes a key, asks for one and opens what is sealed."""
    vault.human_only(APPLY)
    m = Move(cfg, keys, found)
    vault.load_state(write=True)   # refused before any key when the vault's record cannot be written
    if not post_quantum(m.dev["public"]):
        m.dev = vault.device_init(cfg, adapter="age", now=now, found=m.found, rotate=True, pq=True)
        say(f"1. {m.dev['name']}: a post-quantum device key is in the keystore ({m.dev['keystore']}); the classic one is "
            "kept until brain vault device forget-previous")
    if not m.declared():
        others = m.others()
        if others:
            say(f"2. waits on the key of {', '.join(others)}: nothing is declared yet. On each of these machines: {APPLY}, "
                "which prints its public key. Then, on one machine, run this again with --key NAME=age1pq1... for each "
                f"other one. This machine's, to give there (fingerprint {_print(m.dev['public'])}: compare it at the end):")
            say(f"{m.dev['name']}={m.dev['public']}")
            return False
        papers = _papers(m, read, say)
        new = {**{n: k for n, k in m.keys.items()}, m.dev["name"]: m.dev["public"],
               **{n: pub for n, (pub, _) in papers.items()}}
        _prove(m, new, papers)
        m.cfg = _declare(m, new)
        m = Move(m.cfg, None, m.found)
        say(f"4. {m.cfg.file}: every key is post-quantum ("
            + ", ".join(f"{n} {_print(r.age)}" for n, r in m.recs.items()) + ")")
    else:
        papers = {}
    _proofs(m, papers, read, now, say)
    papers = {}
    left = _reseal(m, now, say)
    if left:
        say(f"{left} left as they were: the old keys still open them. Fix what is said above, then run {APPLY} again")
        return False
    say("6. everything this machine keeps is sealed to the new keys. Left to you: merge config.json (and secrets/ when it "
        "changed) in a PR, pull it on every machine, then here: brain vault device forget-previous. Keep the old paper "
        "key, marked old, as long as a copy sealed to it lives anywhere (a backup, a remote, the spool, git's history)")
    return True


def _papers(m: Move, read, say) -> dict[str, tuple[str, str]]:
    """Each recovery key typed from its paper: its name, its (public, secret); the secret in memory only."""
    out: dict[str, tuple[str, str]] = {}
    taken = {r.age for r in m.recs.values()} | {m.dev["public"], *m.keys.values()}
    for n in m.papers():
        say(f"3. the new paper recovery key ({n}):")
        say(PAPER)
        key = vault.ask_key(read, f"the NEW secret key of {n}, the AGE-SECRET-KEY-PQ-1... line, hidden, then Enter: ")
        if not key.startswith("AGE-SECRET-KEY-PQ-"):
            raise VaultError(f"that is a classic key (the old paper, or age-keygen without -pq): nothing of {n} changed")
        try:
            pub = m.ad.derive(key)
        except VaultError:   # bech32 carries a checksum: one letter off and age reads no key
            raise VaultError(f"{n}: age does not read that line as a key (a letter off, on the paper or as typed?): "
                             f"nothing of {n} changed; check the paper and run {APPLY} again") from None
        if not post_quantum(pub) or not vault.AGE_KEY.match(pub):
            raise VaultError(f"{n}: age-keygen gave no post-quantum public key for what was typed: nothing changed")
        if pub in taken:
            raise VaultError(f"{n}: another recipient already holds this key: each is a key of its own")
        taken.add(pub)
        out[n] = (pub, key)
    return out


def _prove(m: Move, new: dict[str, str], papers: dict[str, tuple[str, str]]) -> None:
    """A random value sealed to every key config.json is about to hold, opened with the device key and each paper key
    typed: the keys work together before anything is declared."""
    keys = [new.get(n, r.age) for n, r in m.recs.items()]
    nonce = os.urandom(32)
    with vault._private_dir("p") as tmp:
        (tmp / "nonce").write_bytes(nonce)
        m.ad.seal(tmp / "nonce", tmp / "sealed", keys)
        for who, ident in [(m.dev["name"], vault.device_value(m.cfg)), *((n, k) for n, (_, k) in papers.items())]:
            m.ad.open(tmp / "sealed", tmp / "plain", ident=ident)
            if (tmp / "plain").read_bytes() != nonce:
                raise VaultError(f"the trial seal opened with {who}'s key is not what was sealed: nothing declared")
            (tmp / "plain").unlink()


def _declare(m: Move, new: dict[str, str]) -> config.Config:
    """config.json with every new key, in one atomic write; refused when its recipients changed since they were read."""
    f = m.cfg.file
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"))
        recs = data["vault"]["recipients"]
        same = {n: r.get("age") for n, r in recs.items()} == {n: r.age for n, r in m.recs.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise VaultError(f"{f.name} could not be read again ({type(exc).__name__}): nothing declared") from None
    if not same:
        raise VaultError(f"{f.name}'s recipients changed meanwhile: nothing declared, run it again")
    for n, key in new.items():
        recs[n]["age"] = key
    try:
        vault._write_atomic(f, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    except OSError as exc:
        raise VaultError(f"{f.name} could not be written ({type(exc).__name__}): nothing declared, run it again") from None
    cfg = config._read(f)
    left = [n for n, r in vault.recipients(cfg)[0].items() if not post_quantum(r.age)]
    if left:
        raise VaultError(f"{f.name} still declares a classic key for {', '.join(left)}: run it again")
    return cfg


def _proofs(m: Move, papers: dict[str, tuple[str, str]], read, now, say) -> None:
    """The canary of each new key, then the drill of each recovery key never drilled: before any old copy is replaced."""
    if m.canary_left():
        bad = {n: e["error"] for n, e in vault.canary(m.cfg, now, m.found).items() if e["error"]}
        if bad:
            raise VaultError("the canary failed, no sealed file was touched: "
                             + "; ".join(f"{n}: {e}" for n, e in bad.items()))
        if m.canary_left():
            raise VaultError(f"this machine's key did not open the canary of {m.dev['name']}: no sealed file was touched")
    for n in m.undrilled():
        ident = papers[n][1] if n in papers else vault.ask_key(
            read, f"the secret key of {n}, from its paper (the AGE-SECRET-KEY-PQ-1... line), hidden, then Enter: ")
        vault.drill(m.cfg, n, now=now, found=m.found, ident=ident)
    say("5. every new key opens: the canary is sealed to each, the recovery key is drilled")


def _reseal(m: Move, now, say) -> int:
    """Every sealed file, then every app secret, sealed again; how many could not be (each said, the others go on)."""
    bad = 0
    rows = [(Path(p["file"]).name, p) for p in rotation.reseal(m.cfg, True, now=now, found=m.found)]
    rows += [(f"secret {p['name']}", p) for p in appsecrets.reseal(m.cfg, True, now=now, found=m.found)]
    for name, p in rows:
        if not p.get("done"):
            bad += 1
            say(f"   {name}: {p.get('error') or 'not sealed again'}")
    if len(rows) > bad:
        say(f"   {len(rows) - bad} sealed again to the new keys")
    return bad


def main(cfg: config.Config, specs: list[str] | None, run: bool) -> int:
    """``brain vault reseal --pq [--key NAME=KEY]... [--apply]``: exit 0 for a plan or a finished move, 1 when it waits
    or something was left (a refusal is the caller's exit 2)."""
    keys = parse_keys(specs)
    if run:
        return 0 if apply(cfg, keys, say=lambda line: print(line, flush=True)) else 1
    steps = plan(cfg, keys)
    print("every key of the vault to post-quantum, together (nothing is sealed twice):")
    print("\n".join(render(steps)))
    if any(state != DONE for state, _ in steps[:-1]):
        print(f"plan only: {APPLY}, in your own terminal, runs what is left; docs: {vault.RUNBOOK}", file=sys.stdout)
    return 0
