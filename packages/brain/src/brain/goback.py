"""``brain update --to vX.Y.Z``: this machine's engine back to a version it kept (wi-brain-init-slot-rollback).

``brain update`` installs each version in a slot of its own and keeps the ones before it (brain.slots). This is the
way back to one of them, or forward again to one: a plan, then on the owner's yes the switch, with no download:

- **Which versions**: the slots still on this machine (:func:`kept`), each holding the engine its name says. Another
  version is refused, and the kept ones are named: nothing is installed here.
- **Whether that version reads this brain**, before anything moves (:func:`unreadable`). The version itself says it,
  run from its slot: ``brain migrate --plan`` (config.json and this machine's own files, each with its ``v``) and
  ``brain check`` (the records, the graph against its schema, the registry). A file written by a newer format, or an
  error the running engine does not find too, refuses the way back, and the plan says which.
- **The switch** is brain update's own (brain.update.switch_in): the slot's health gate, ``<BRAIN_HOME>/venv`` linked
  to it, the watchdog, and back to the version that ran when it does not answer.
- **The pin** follows as in brain update (COMPAT-5): written, committed and ``brain sync`` run by the version gone back
  to, for a brain that declares no installer; shown, to move by a reviewed PR, for one that does. A pin that could not
  be committed (config.json with changes, a detached HEAD) refuses the whole plan, so that the engine and its pin never
  part half way.

The owner's gesture, as brain update: never from a Claude Code session, never on its own.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from . import __version__, config, paths, slots, update

TIMEOUT_S = 1800                      # brain check on a large brain takes minutes
NEWER = "written by brain >"          # what every reader says of a file above the version it reads (brain.schema)
ERROR = re.compile(r"^\s*error\b|^Traceback |\b[1-9]\d* error\(s\)", re.I)
GRAPH_ERRORS = re.compile(r"^\d+ store validation error\(s\):")   # research_graph check: one error per line below it
SECTION = ("== ", "$ ")               # the lines brain check opens a part with
RENDER_STALE = re.compile(r"^brain render: \d+ file\(s\) not current", re.M)   # the hooks carry their engine's version


# --- the versions kept ---

def kept() -> list[tuple[str, Path]]:
    """The versions this machine can go to, newest first: (tag, slot) of each slot that is not the active one and
    holds the engine its name says (an installer that installed in place may have put another in it)."""
    folder, live = slots.slots_dir(), slots.active()
    if not folder.is_dir():
        return []
    found = [p for p in folder.iterdir() if slots.SLOT_RE.match(p.name) and p.is_dir() and not slots.is_link(p)
             and not (live and _same(p, live)) and slots.python_of(p).is_file()
             and f"v{update.venv_version(slots.python_of(p))}" == p.name]
    return [(p.name, p) for p in sorted(found, key=lambda p: update.version_of(p.name), reverse=True)]


def _same(a: Path, b: Path) -> bool:
    try:
        return a.samefile(b)
    except OSError:
        return False


# --- does it read this brain ---

def _run(py: Path, root: Path | None, args: list[str], runner) -> subprocess.CompletedProcess:
    # -I: the slot's own engine, never one that PYTHONPATH or the current folder would put first
    cmd = [str(py), "-I", "-m", "brain", *(["--root", str(root)] if root else []), *args]
    try:
        return runner(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                      stdin=subprocess.DEVNULL, timeout=TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:   # said as a failure, never raised
        return subprocess.CompletedProcess(cmd, 127, "", f"{type(exc).__name__}: {exc}")


def _text(done) -> str:
    return f"{done.stdout or ''}\n{done.stderr or ''}"


def _last(done) -> str:
    said = [ln.strip() for ln in _text(done).splitlines() if ln.strip()]
    return said[-1] if said else "nothing said"


def errors(text: str) -> list[str]:
    """The lines of ``brain check``'s output that say a file it cannot read or an error, in their order."""
    out, graph = [], False
    for line in text.splitlines():
        if GRAPH_ERRORS.match(line):
            graph = True
        elif graph and line.startswith(SECTION):
            graph = False
        elif line.strip() and (graph or NEWER in line or ERROR.search(line)):
            out.append(line.strip())
    return out


def _key(line: str) -> str:
    """An error as two engines share it: « written by brain > X » names the engine that reads."""
    return line.split(NEWER)[0]


def unreadable(to: Path, root: Path | None, runner=subprocess.run) -> list[str]:
    """Why the engine of the slot ``to`` cannot take this brain and this machine over as they are; [] when it can.
    Read-only: that engine's own ``brain migrate --plan`` and ``brain check``. An error the running engine finds too
    is the brain's own, not the versions': it does not hold the way back."""
    done = _run(slots.python_of(to), root, ["migrate", "--plan", "--json"], runner)
    try:
        files = json.loads(done.stdout)["files"]
        out = [f"{f['file']}: {f['why']}" for f in files if f["status"] == "newer"]
    except (ValueError, KeyError, TypeError):
        return [f"brain {to.name} could not say which files it reads (brain migrate --plan, exit {done.returncode}: "
                f"{_last(done)})"]
    if out or root is None:
        return out
    then = _run(slots.python_of(to), root, ["check"], runner)
    if then.returncode not in (0, 1):
        return [f"brain {to.name} could not check this brain (brain check, exit {then.returncode}: {_last(then)})"]
    found = errors(_text(then))
    if not found and (then.returncode == 0 or RENDER_STALE.search(then.stdout or "")):
        return []   # all green, or only the plugin to render again, which brain sync does after the switch
    now = _run(Path(sys.executable), root, ["check"], runner)
    known = {_key(line) for line in errors(_text(now))}
    out = [line for line in found if _key(line) not in known]
    if not found and now.returncode == 0:
        out = [f"brain check fails under {to.name} and passes under {__version__} ({_last(then)})"]
    return out


# --- the plan ---

def plan(root: Path | None, to: str, *, runner=subprocess.run) -> dict:
    """What ``brain update --to`` would do: brain.update.plan's keys, those of an install empty, and ``to`` (the
    version asked), ``kept`` (the tags of :func:`kept`), ``unreadable`` (:func:`unreadable`'s lines) and ``back``
    (whether it is an older version). ``blocked`` says why there is nothing to run ('' when there is)."""
    have, want = kept(), update.version_of(to if to.startswith("v") else f"v{to}")
    py = update.venv_python()
    live = slots.active()
    installed = update.venv_version(py) or __version__
    tag = "v" + ".".join(map(str, want)) if want else to
    p = {"installed": installed, "to": to, "tag": tag, "latest": tag[1:], "python": str(py), "slot": None,
         "launcher": None, "pin": None, "stamps": None, "root": None, "kept": [t for t, _ in have], "unreadable": [],
         "back": bool(want and want < (update.version_of(installed) or (0, 0, 0))), "blocked": ""}
    there = ", ".join(p["kept"]) or "none"
    if not want:
        p["blocked"] = f"{to!r} is no version (vX.Y.Z); kept on this machine: {there}"
    elif paths.installed_checkout():
        p["blocked"] = f"brain is installed editable from {paths.installed_checkout()}: check out {tag} there instead"
    elif py != slots.python_of(slots.active_path()):
        p["blocked"] = f"$BRAIN_PYTHON names {py}, not {slots.active_path()}: nothing here to switch"
    elif tag == f"v{installed}":
        p["blocked"] = f"brain {installed} is the version that runs"
    elif tag not in p["kept"]:
        p["blocked"] = (f"brain {tag} is not kept on this machine (kept: {there}); brain update keeps the last "
                        f"{slots.KEEP} versions, and this command downloads none")
    if p["blocked"]:
        return p
    dest = dict(have)[tag]
    cfg = config.load(root)
    home = cfg.root if cfg.file else None
    p["slot"], p["root"] = str(dest), str(home) if home else None
    p["blocked"] = _plan_pin(p, cfg, runner)
    if p["blocked"]:
        return p
    p["unreadable"] = unreadable(dest, home, runner)
    if p["unreadable"]:
        p["blocked"] = f"brain {tag} cannot take over what brain {live.name if live else installed} wrote"
        return p
    pair = update.launcher(py)
    p["launcher"] = [str(pair[0]), str(pair[1])] if pair else None
    p["stamps"] = update.stamps_root(root)
    return p


def _plan_pin(p: dict, cfg, runner) -> str:
    """The pin's step (COMPAT-5) into ``p``; why it holds the whole plan ('' when it does not)."""
    pin = update.engine(cfg.root)[1] if cfg.file else None
    if not pin or pin == p["tag"]:
        return ""
    by_pr = (cfg.error or update.declared_installer(cfg.root) or config.unexpected(cfg)
             or not update.version_of(pin))
    if not by_pr:
        why = update.pin_branch(cfg.root, cfg.file.name, runner)[1]
        if why:
            return f"engine.pin cannot follow to {p['tag']}: {why}"
    p["pin"] = {"file": str(cfg.file), "from": pin, "to": p["tag"], "move": "pr" if by_pr else "write"}
    return ""


def lines(p: dict) -> list[str]:
    """The plan in text."""
    if p["blocked"]:
        out = [f"brain {p['installed']} runs; not switched: {p['blocked']}"]
        out += [f"  {line}" for line in p["unreadable"]]
        if p["unreadable"]:
            out.append("Nothing changed. A file brain migrate --apply moved has its copy named in "
                       "<BRAIN_HOME>/migrate/applied.jsonl (docs/formats.md, « The way back »)")
        return out
    tag, link = p["tag"], slots.active_path()
    steps = [f"check    done: brain {tag} reads this brain and this machine's files",
             f"gate     run by {tag} before the switch: brain --version, brain doctor --quick, and the guards letting "
             "git status pass",
             f"switch   {link} -> {p['slot']} (a link renamed, even while a brain runs; nothing downloaded); then "
             f"brain --version through it and the launcher, else back to {p['installed']}"]
    if p["stamps"]:
        steps.append(f"stamps   brain check --public --refresh by brain {tag}")
    out = [f"brain {p['installed']} runs; {tag} is kept on this machine"]
    if p["back"]:
        out.append(f"Going back loses what the versions after {tag} fixed, until you update again.")
    return [*out, "", f"The plan (brain update --to {tag} --yes runs it, on the owner's yes):",
            *(f"  {s}" for s in [*steps, *update.pin_lines(p), f"restart  brain tui and the sessions, to run {tag}"])]


# --- applying it: the owner's gesture only ---

def apply(p: dict, runner=subprocess.run) -> tuple[int, list[str]]:
    """Run the plan: (exit code, what was done)."""
    if p["blocked"]:
        return 1, [p["blocked"]]
    # the steps after the switch run in this process, whose own package's path then leads to the other version: what
    # they import is loaded now
    from . import jsonkeep, public, stateio  # noqa: F401

    failed, out, _ = update.switch_in(p, Path(p["slot"]), p["latest"], runner)
    if failed:
        return 1, out
    code, done = update.after_switch(p, runner)
    out += done
    if p["back"]:
        out.append("note     brain update offers the latest version again: wait for the one that fixes what sent you "
                   "back")
    return code, out


def main(root: Path | None, to: str, *, check_only: bool, yes: bool, as_json: bool, refused: str = "",
         ask=None, out=print) -> int:
    """brain update --to: the plan (always), then on the owner's yes (--yes, or y in a terminal) the switch."""
    p = plan(root, to)
    out(json.dumps(p, ensure_ascii=False, indent=1, sort_keys=True) if as_json else "\n".join(lines(p)))
    if p["blocked"]:
        return 1
    if check_only:
        return 0
    if refused:
        out(f"brain update: {refused}; run it yourself in a terminal")
        return 1
    if not yes and not _owner_says_yes(p, ask, out):
        return 0
    code, done = apply(p)
    out("\n".join(done))
    return code


def _owner_says_yes(p: dict, ask, out) -> bool:
    moving = f", move engine.pin to {p['tag']}, commit it and run brain sync" if update.pin_writes(p) else ""
    if ask is None and not sys.stdin.isatty():
        out(f"brain update --to {p['tag']} --yes switches to it")
        return False
    if (ask or input)(f"Switch to brain {p['tag']}{moving} now? [y/N] ").strip().lower() in ("y", "yes", "o", "oui"):
        return True
    out("nothing switched")
    return False
