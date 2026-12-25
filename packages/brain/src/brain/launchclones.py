"""What a launched machine's checkouts still lack once they are cloned (brain.launch, its ``clones`` step;
wi-brain-launch-clone-hooks): the pre-push hook, by the writer of ``brain prepush install``, and what the brain's own
installer puts in the checkouts it finds. Read from the machine each time: a run cut between a clone and its hook, or a
clone made by hand, reads as to do."""

from __future__ import annotations

import os
from pathlib import Path

from . import config, engineclone, prepush, projectclone, update


def where(plan: projectclone.Plan, t: projectclone.Target) -> Path:
    """Where the target is, or would be: a path the registry declares absolute has none in the plan."""
    return Path(t.path) if t.path else plan.registry / os.path.expanduser(t.rel)


def unhooked(plan: projectclone.Plan) -> tuple[list[tuple[str, prepush.Plan]], list[str]]:
    """([(checkout, its hook's plan)] where the brain's pre-push hook is to write: none there, or an older one of its own;
    what to say of the others that do not run it). It is written in a checkout's own git folder alone: ``core.hooksPath``
    may name a folder all the owner's repos share, or one in the work tree, and a linked worktree's hooks are another
    checkout's. A hook of the owner's, whatever it is, and hooks that do not read are left. A folder that is no checkout
    has none to write."""
    lacking, said = [], []
    for t in plan.targets:
        path = where(plan, t)
        if t.state == projectclone.CLONE or not (path / ".git").exists():
            continue
        p = prepush.plan(path)
        if p.state == "foreign":
            said.append(f"{t.rel}: no hook runs there, its pre-push hook is {p.error}" if p.dead else
                        f"{t.rel}: its pre-push hook is {p.error}: nothing is written through a link" if p.error else
                        f"{t.rel} keeps its own pre-push hook")
        elif p.file and _switched_off(Path(p.file).parent):
            said.append(f"{t.rel} has its hooks switched off (core.hooksPath is {Path(p.file).parent.as_posix()}, no folder): "
                        "nothing keeps a push off main there")
        elif p.state != "ok" and p.file and not _own_folder(path, Path(p.file)):
            there = "an older hook of the brain's there" if p.state == "update" else "no hook of the brain's there"
            said.append(f"{t.rel} has its hooks elsewhere (core.hooksPath, or a linked worktree) and {there}: yours to "
                        f"write, {p.file}")
        elif p.state == "error":
            said.append(f"{t.rel}: its hooks do not read ({p.error}), left as they are")
        elif p.state != "ok":
            lacking.append((t.rel, p))
    return lacking, said


def dead_links(plan: projectclone.Plan) -> list[prepush.Plan]:
    """The checkouts whose own pre-push hook is a link that leads nowhere: the owner's to take out, then the hook is
    written. In a folder shared by other repos it is said alone (:func:`unhooked`), as any hook is there."""
    plans = [(path, prepush.plan(path)) for t in plan.targets if t.state != projectclone.CLONE
             and ((path := where(plan, t)) / ".git").exists()]
    return [p for path, p in plans if p.dead and _own_folder(path, Path(p.file))]


def _switched_off(hooks: Path) -> bool:
    """``hooks`` is no folder (/dev/null, by habit, which Python on Windows says is not there): git runs no hook, and none
    can be written."""
    return hooks.as_posix() == "/dev/null" or hooks.exists() and not hooks.is_dir()


def _own_folder(checkout: Path, hook: Path) -> bool:
    own = os.path.join(os.path.realpath(checkout / ".git"), "hooks")
    return os.path.normcase(os.path.realpath(hook.parent)) == os.path.normcase(own)


def write_hooks(plan: projectclone.Plan) -> tuple[int, list[str]]:
    """The pre-push hook written where :func:`unhooked` says: (exit code, what to say)."""
    rc, said = 0, []
    for rel, p in unhooked(plan)[0]:
        try:
            prepush.apply(p)
            said.append(f"{rel}: pre-push hook written")
        except OSError as exc:
            rc = 1
            said.append(f"{rel}: pre-push hook not written ({type(exc).__name__}: {exc})")
    return rc, said


def own_setup(root: Path, cfg: config.Config, plan: projectclone.Plan) -> Path | None:
    """The engine's clone when the brain's own installer (config.json ``engine.installer``) has still to set it up: that
    installer writes a post-checkout hook, and the settings that go with it, in the registry's checkout and in the
    engine's beside it, those that are there when it runs, so not in one ``brain launch`` clones after it. Read from the
    machine: the registry's checkout has that hook and the engine's has none. Another hook there is left as it is."""
    script = update.installer(root)
    engine = engineclone.find(root, cfg)[0] if script else None
    if engine is None or plan.registry is None or engine == plan.registry or engine.parent != plan.registry.parent:
        return None
    mine, its = _checkout_hook(plan.registry), _checkout_hook(engine)
    return engine if mine and its and not its.exists() and _written_by(script, mine) else None


def _checkout_hook(repo: Path) -> Path | None:
    f = prepush.plan(repo).file
    return Path(f).with_name("post-checkout") if f else None


def _written_by(script: Path, hook: Path) -> bool:
    """The first comment of ``hook``, which says who wrote it, is in the installer's own text. A later one may be in any
    script (a linter's directive): another tool's hook (git lfs's) is not the installer's."""
    try:
        lines, text = hook.read_text(encoding="utf-8").splitlines(), script.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return False
    first = next((ln.strip() for ln in lines if ln.startswith("# ")), "")
    return len(first) > 20 and first in text
