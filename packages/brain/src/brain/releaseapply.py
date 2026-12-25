"""The install in one owner gesture (wi-brain-release-apply; docs/release.md, « 4. The pin and the machines »).

``brain release apply`` installs the engine at the planning brain's ``engine.pin`` on this machine, after its pin PR
merged: its plan, one y (``--yes`` in a script of the owner's), then in order, stopping at the first step that fails
and saying which:

1. **plan**: this checkout fast-forwarded to its remote's default branch, by the engine clone's rule
   (brain.engineclone.pull: on that branch, clean and in no operation only; never a switch, a reset or a stash), before
   the y, since the plan shown is the pulled pin's; left as it is, and said, in any other state, in an agent's session
   (any marker of one, brain.gestures.agent_session), where nobody can answer the y (no terminal, no ``--yes``) and
   with ``--offline``. Its pin checked against the one on the default branch (``git fetch``, then
   brain.releasestatus.pin_of; ``--offline``: as last fetched), refused when they differ (a checkout that could not be
   pulled, a pin branch's worktree: the installer reads the brain's main checkout) and when config.json's pin is an
   uncommitted change (a pull git stopped half way, which stops the apply by itself too, leaves one: the new pin beside
   the old files; any other changed file is no refusal); then the brain's own installer
   (config.json ``engine.installer``, from the brain's root) run without arguments: its plan, shown as it prints it
   (a plan that fails stops here, before the y);
2. **install**: the installer with ``-Apply``, in the owner's terminal (its output and prompts there), told by
   ``$BRAIN_RELEASE_APPLY`` to leave its own last step, the verify, to step 5;
3. **version**: ``brain --version`` of the engine now installed, the one the hooks run (``<BRAIN_HOME>/venv``'s
   interpreter, ``-I -m brain``; else the ``brain`` on the PATH), against ``engine.pin``;
4. **clone**: the owner's engine clone fast-forwarded (brain.engineclone: on its remote's default branch, clean and
   in no operation only; never a switch, a reset or a stash; any other state is said, not a failure);
5. **verify**: ``brain release verify`` with that engine (``--no-tests`` passed on);
6. **sessions**: the open sessions of this machine named, to restart by the owner (a notice: nothing is restarted
   or sent; a session index that cannot be read is said).

On Windows the apply runs from the launcher the installer swaps (``<BRAIN_HOME>/bin/brain.exe``), which an engine
held open while it ran until brain/__init__.py dropped it from ``sys.path`` (wi-brain-release-apply-launcher-swap):
the installer then failed at its link step. An older engine's apply still holds it; the installer then leaves the new
launcher beside it (Set-Launcher's ``pending``, not a failure: the one in place runs the same venv) for its next run.

Every captured call is bounded, its process tree stopped at the deadline (brain.engineclone.bounded). A brain
without an installer of its own is refused (``brain update`` is its one gesture). An owner gesture (brain.gestures,
category release: never queued, the installer needs the owner's terminal): refused in an agent's session after the
plan, and by the owner guard.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

STEPS = ("install", "version", "clone", "verify", "sessions")
APPLY_ENV = "BRAIN_RELEASE_APPLY"   # set for the installer alone: its verify (Update-Proof) is this command's step
PLAN_TIMEOUT_S = 300
VERSION_TIMEOUT_S = 60
NOTICE_STATES = ("running", "asking", "idle", "stale")   # a session whose process may still run the old engine
Runner = Callable[..., subprocess.CompletedProcess]


class ApplyError(ValueError):
    """Nothing to apply here: no planning brain, no pin, no installer (exit 2)."""


@dataclass
class ApplyPlan:
    root: Path
    pin: str
    installer: Path
    brain: list[str] = field(default_factory=list)   # the engine's command for version and verify ([]: resolved then)
    lines: list[str] = field(default_factory=list)


def installer_argv(script: Path, args: list[str]) -> list[str]:
    """The process that runs the installer: a .py with this interpreter, else brain.detail.script_argv (PowerShell
    for a .ps1, sh for a .sh, else the file itself)."""
    if script.suffix.lower() == ".py":
        return [sys.executable, str(script), *args]
    from . import detail
    return detail.script_argv(script, args)


def new_brain() -> list[str]:
    """The engine installed, read after the install: ``<BRAIN_HOME>/venv``'s interpreter (what the hooks run; a
    blue-green slot's link included), else the brain command on the PATH, else this interpreter's ``-m brain``."""
    from . import slots
    py = slots.python_of(slots.active_path())
    if py.is_file():
        return [str(py), "-I", "-m", "brain"]
    exe = shutil.which("brain")
    return [exe] if exe else [sys.executable, "-m", "brain"]


def plan(root: Path, *, brain: list[str] | None = None) -> ApplyPlan:
    from . import release, update
    try:
        cfg = release._config_of(root)
    except release.ReleaseError as exc:
        raise ApplyError(str(exc)) from None
    eng = cfg.data.get("engine") if isinstance(cfg.data.get("engine"), dict) else {}
    pin = eng.get("pin")
    if not isinstance(pin, str) or not update.version_of(pin):
        raise ApplyError(f"{cfg.file}: engine.pin is {pin!r}, not a release tag vX.Y.Z")
    name = eng.get("installer")
    if not isinstance(name, str) or not name:
        raise ApplyError(f"{cfg.file}: no engine.installer: brain update is this brain's install, in one gesture")
    script = (cfg.root / name).resolve()
    if not script.is_file():
        raise ApplyError(f"{script}: the installer config.json engine.installer names is missing")
    p = ApplyPlan(root=cfg.root, pin=pin, installer=script, brain=list(brain or []))
    p.lines = [
        f"plan     {script.name}: its plan, shown above (run without arguments)",
        f"install  {script.name} -Apply (its output and prompts in this terminal)",
        f"version  brain --version of the engine now installed (<BRAIN_HOME>/venv) against engine.pin {pin}",
        "clone    the engine clone fast-forwarded when on its default branch and clean (never switched, reset or "
        "stashed)",
        "verify   brain release verify (the after-install checks, recorded for brain release status)",
        "sessions the open sessions named, to restart yourself (nothing is restarted)",
    ]
    return p


def pull(p: ApplyPlan, runner: Runner, offline: bool, refusal: str, unanswered: bool = False
         ) -> tuple[bool, bool, str]:
    """(moved, stopped half way, what to say): the planning checkout fast-forwarded by the engine clone's rule
    (brain.engineclone.pull),
    in the owner's terminal alone: not where the install is refused, in an agent's session by any of its markers, nor
    when nobody can answer the y (``unanswered``). Left, it is judged by pin_check as before."""
    from . import engineclone, gestures
    if offline:
        return False, False, "--offline: the planning checkout left as it is"
    if refusal or gestures.agent_session():
        return False, False, "left to the owner's terminal: the planning checkout is not pulled here"
    if unanswered:
        return False, False, "no terminal to answer y: the planning checkout left as it is (--yes pulls it)"
    res = engineclone.pull(p.root, runner)
    return res.state == engineclone.PULLED, res.half, res.line


def pin_check(p: ApplyPlan, runner: Runner, offline: bool) -> tuple[bool, str]:
    """(ok, what to say): this checkout's pin against the default branch's, fetched first unless ``offline``; a pin
    that cannot be read on the default branch is said, not refused. Refused too when config.json's pin is not HEAD's:
    an uncommitted change of it may be a pull stopped half way, the rest of the checkout older than its pin."""
    from . import engineclone, releasestatus
    if not offline:
        try:
            runner(["git", "-C", str(p.root), "fetch", "--quiet", "origin"], capture_output=True, text=True,
                   encoding="utf-8", errors="replace", timeout=VERSION_TIMEOUT_S, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass   # pin_of then reads what was last fetched, or says it cannot
    main, _, why = releasestatus.pin_of(p.root, runner=runner, offline=offline)
    here = _head_pin(p.root, runner) if main in (None, p.pin) else p.pin   # else refused below
    if here != p.pin and here is not None:
        return False, (f"config.json pins {p.pin} here, an uncommitted change: HEAD pins {here or 'none'}; a pull "
                       "stopped half way leaves one, the other files older than the pin: "
                       + engineclone.aside(p.root, runner))
    if main is None:
        return True, f"pin      {p.pin} (the default branch's pin unknown: {why or 'not read'})"
    if main != p.pin:
        return False, (f"this checkout pins {p.pin}, the default branch {main}: bring the brain's main checkout to its "
                       "default branch (or wait for the pin PR) and run it there; the installer reads the main "
                       "checkout")
    return True, f"pin      {p.pin}, as on the default branch"


def _head_pin(root: Path, runner: Runner, ref: str = "HEAD") -> str | None:
    """engine.pin of the config.json HEAD (or ``ref``) holds ('' when it names none); None when git cannot say (no repository, a
    config.json it does not track)."""
    from . import releasestatus
    rc, text, _ = releasestatus._run(runner, ["git", "-C", str(root), "show", f"{ref}:./config.json"])
    if rc != 0:
        return None
    try:
        engine = json.loads(text.lstrip("\ufeff")).get("engine")
    except (ValueError, AttributeError):
        return None
    pin = engine.get("pin") if isinstance(engine, dict) else None
    return pin if isinstance(pin, str) else ""


def show_plan(p: ApplyPlan, runner: Runner, out) -> tuple[bool, str]:
    """The installer's plan (no -Apply), printed; (ok, why)."""
    argv = installer_argv(p.installer, [])
    try:
        r = runner(argv, cwd=str(p.root), capture_output=True, text=True, encoding="utf-8", errors="replace",
                   timeout=PLAN_TIMEOUT_S, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False, f"{p.installer.name}'s plan did not end in {PLAN_TIMEOUT_S}s (stopped)"
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"{p.installer.name} could not run ({exc.__class__.__name__}: {exc})"
    text = ((r.stdout or "") + (r.stderr or "")).rstrip()
    if text:
        out(text)
    return (True, "") if r.returncode == 0 else (False, f"{p.installer.name}'s plan failed (exit {r.returncode})")


# --- the steps: (outcome, detail), outcome done, same, skipped or failed ---

def _install(p: ApplyPlan, ctx: dict) -> tuple[str, str]:
    argv = installer_argv(p.installer, ["-Apply"])
    try:   # the owner's terminal: the installer's own output and prompts (no capture)
        r = ctx["runner"](argv, cwd=str(p.root), env={**os.environ, APPLY_ENV: "1"})
    except (OSError, subprocess.SubprocessError) as exc:
        return "failed", f"{p.installer.name} -Apply could not run ({exc.__class__.__name__})"
    if r.returncode != 0:
        return "failed", f"{p.installer.name} -Apply failed (exit {r.returncode}): its output above says where"
    ctx["brain"] = p.brain or new_brain()   # read after the install: the engine it put in place
    return "done", f"{p.installer.name} -Apply"


def _version(p: ApplyPlan, ctx: dict) -> tuple[str, str]:
    from . import update
    try:
        r = ctx["capture"]([*ctx["brain"], "--version"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=VERSION_TIMEOUT_S, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return "failed", f"brain --version could not run ({exc.__class__.__name__}): {' '.join(ctx['brain'])}"
    said = (r.stdout or r.stderr or "").strip()
    got = update.version_of(said.split()[-1]) if said else None
    if r.returncode != 0 or got is None:
        return "failed", f"brain --version said {said[:120] or 'nothing'!r} (exit {r.returncode})"
    if got != update.version_of(p.pin):
        return "failed", f"brain {said.split()[-1]} runs, not the pin {p.pin}: the install did not take"
    return "done", f"brain {said.split()[-1]} = engine.pin {p.pin}"


def _clone(p: ApplyPlan, ctx: dict) -> tuple[str, str]:
    from . import engineclone, release
    if ctx["offline"]:
        return "skipped", "--offline: the engine clone left as it is"
    res = engineclone.refresh(p.root, cfg=release._config_of(p.root))   # its git calls bounded, their tree stopped
    if res.clone is None:
        return "skipped", res.said() or "no engine clone named (config.json engine.clone) or registered here"
    outcome = {engineclone.PULLED: "done", engineclone.SAME: "same"}.get(res.state, "skipped")
    return outcome, res.said()   # a clone left as it is is said, never a failure of the install


def _verify(p: ApplyPlan, ctx: dict) -> tuple[str, str]:
    argv = [*ctx["brain"], "release", "verify", "--planning", str(p.root)] + ([] if ctx["tests"] else ["--no-tests"])
    try:
        r = ctx["runner"](argv, cwd=str(p.root))
    except (OSError, subprocess.SubprocessError) as exc:
        return "failed", f"brain release verify could not run ({exc.__class__.__name__})"
    if r.returncode != 0:
        return "failed", f"brain release verify failed (exit {r.returncode}): its lines above, its logs under " \
                         "$BRAIN_HOME/release/"
    return "done", "brain release verify passed"


def open_sessions() -> list[str] | None:
    """The sessions of this machine that may still run the engine that was there: running, asking, idle or stale, not
    archived (a session with no transcript here is another machine's); None when the index cannot be read."""
    from . import sessions
    try:
        tree = sessions.load(briefs=False)
        out = []
        for node in tree.nodes.values():
            if node.get("archived"):
                continue
            state = sessions.state_of(node, tree.ends)
            if state in NOTICE_STATES:
                ident = sessions.short(node.get("host_id") or node.get("session") or "")
                out.append(" ".join(f"{ident} {str(node.get('title') or '')[:60]} ({state})".split()))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):   # an unreadable app index, ledger or
        return None                                                         # transcript: said by the step
    return sorted(out)


def _sessions(p: ApplyPlan, ctx: dict) -> tuple[str, str]:
    found = ctx["sessions"]()
    if found is None:
        return "done", (f"the open sessions could not be listed here: restart every Claude Code session that runs, to "
                        f"run {p.pin}")
    if not found:
        return "done", f"no open session found: new ones run {p.pin}"
    return "done", f"restart these {len(found)} session(s) to run {p.pin} (nothing restarted):\n" + "\n".join(found)


RUN = {"install": _install, "version": _version, "clone": _clone, "verify": _verify, "sessions": _sessions}


def run(p: ApplyPlan, *, runner: Runner = subprocess.run, capture: Runner | None = None, tests: bool = True,
        offline: bool = False, sessions=open_sessions, say: Callable[[str], object] = print) -> list[dict]:
    """Each step in order, said as it ends; the first that fails stops the rest (in the rows as ``not run``)."""
    from . import engineclone
    ctx = {"runner": runner, "capture": capture or engineclone.bounded, "tests": tests, "offline": offline,
           "sessions": sessions, "brain": p.brain}
    rows, failed = [], False
    for name in STEPS:
        if failed:
            rows.append({"step": name, "outcome": "not run", "detail": ""})
            continue
        outcome, detail = RUN[name](p, ctx)
        rows.append({"step": name, "outcome": outcome, "detail": detail})
        say(f"{name:<9}{outcome:<8}{detail}".rstrip().replace("\n", "\n  "))
        failed = outcome == "failed"
    return rows


def _unanswered(args, ask) -> bool:
    """Whether nobody can answer the y: no --yes and no terminal."""
    return not args.yes and ask is None and not sys.stdin.isatty()


def _owner_says_no(args, p: ApplyPlan, refusal: str, ask, out) -> int | None:
    """The exit code when nothing runs (an agent's session, no terminal and no --yes, a no), else None."""
    if refusal:
        out(f"brain release apply: {refusal}; run it yourself in a terminal")
        return 1
    if args.yes:
        return None
    if _unanswered(args, ask):
        out("brain release apply: no terminal to answer y; --yes runs it (nothing installed)")
        return 1
    if (ask or input)(f"Install {p.pin} on this machine now? [y/N] ").strip().lower() in ("y", "yes", "o", "oui"):
        return None
    out("nothing installed")
    return 0


def main(args, *, runner: Runner = subprocess.run, capture: Runner | None = None, brain: list[str] | None = None,
         ask=None, out=print, refused: str | None = None, sessions=open_sessions) -> int:
    """brain release apply: the plan (always: the pin checked, the installer's own), then, in the owner's terminal and
    on their y, the steps."""
    from . import detail, engineclone, release
    capture = capture or (engineclone.bounded if runner is subprocess.run else runner)
    root = release.planning_root(args)
    if root is None:
        print("brain release apply: no planning brain: --planning names it (or --root, or a personal brain)",
              file=sys.stderr)
        return 2
    refusal = detail.refused() if refused is None else refused
    moved, half, pulled = False, False, ""
    try:
        p = plan(root, brain=brain)
        moved, half, pulled = pull(p, capture, args.offline, refusal, _unanswered(args, ask))
        p = plan(root, brain=brain) if moved else p   # the pulled checkout's pin and installer
    except ApplyError as exc:
        print(f"brain release apply: {exc}" + (f" (the planning checkout was pulled first: {pulled})" if moved else ""),
              file=sys.stderr)
        return 2
    out(f"apply    engine.pin {p.pin} of {p.root} on this machine")
    out(f"pull     {pulled}")
    if half:
        out("stopped  at plan: the planning checkout is not as it was, see the line above; nothing installed")
        return 1
    ok, said = pin_check(p, capture, args.offline)
    if not ok:
        out(f"stopped  at plan: {said}; nothing installed")
        return 1
    out(said)
    ok, why = show_plan(p, capture, out)
    out("\n".join(p.lines))
    if not ok:
        out(f"stopped  at plan: {why}; nothing installed")
        return 1
    stop = _owner_says_no(args, p, refusal, ask, out)
    if stop is not None:
        return stop
    rows = run(p, runner=runner, capture=capture, tests=args.tests, offline=args.offline, sessions=sessions, say=out)
    failed = next((r for r in rows if r["outcome"] == "failed"), None)
    if failed:
        out(f"stopped  at {failed['step']}: the steps after it did not run; fix it, then run it again")
        return 1
    out(f"next     brain release status {p.pin.lstrip('v')}")
    return 0
