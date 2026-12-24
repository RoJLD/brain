"""What a launched machine's checkouts still lack once they are cloned (brain.launch, its ``clones`` step;
wi-brain-launch-clone-hooks): the pre-push hook, by the writer of ``brain prepush install``, and what the brain's own
installer puts in the checkouts it finds. Read from the machine each time: a run cut between a clone and its hook, or a
clone made by hand, reads as to do."""

from __future__ import annotations

from pathlib import Path

from . import config, engineclone, prepush, projectclone, update


def unhooked(plan: projectclone.Plan) -> tuple[list[tuple[projectclone.Target, prepush.Plan]], list[str]]:
    """([(target, its hook's plan)] of the checkouts here with no pre-push hook, or whose hooks do not read; the paths
    of those that keep a hook of their own). A folder that is no checkout has none to write."""
    lacking, own, seen = [], [], set()
    for t in plan.targets:
        if t.state != projectclone.HERE or not t.path or not (Path(t.path) / ".git").exists():
            continue
        p = prepush.plan(Path(t.path))
        if p.file and p.file in seen:   # a hooks folder two checkouts share
            continue
        seen.add(p.file)
        if p.state in ("write", "error"):
            lacking.append((t, p))
        elif p.state == "foreign":
            own.append(t.rel)
    return lacking, own


def write_hooks(plan: projectclone.Plan) -> tuple[int, list[str]]:
    """The pre-push hook written where it lacks: (exit code, what to say)."""
    rc, said = 0, []
    for t, p in unhooked(plan)[0]:
        try:
            if p.state == "error":
                raise OSError(p.error)
            prepush.apply(p)
            said.append(f"{t.rel}: pre-push hook written")
        except OSError as exc:
            rc = 1
            said.append(f"{t.rel}: pre-push hook not written ({type(exc).__name__}: {exc})")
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
    """A comment of ``hook`` is in the installer's own text: another tool's hook (git lfs's) is not the installer's."""
    try:
        lines, text = hook.read_text(encoding="utf-8").splitlines(), script.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return False
    return any(ln.strip() in text for ln in lines if ln.startswith("# ") and len(ln) > 20)
