"""The registry's stacks for what watches them (brain.status, brain.alerts, the cockpit), read project by project when
one of them cannot be (wi-brain-alerts-one-bad-stacks-file).

brain.stacks.load refuses the whole registry at the first mistake, which is right for a command that starts a stack and
wrong for a watch: one project's file hid the stacks that fall in every other. Here a mistake is its own project's: its
stacks are not read, ``bad`` says why, and the others are. A name that two projects declare is neither's, so both are.
"""

from __future__ import annotations

from pathlib import Path

from . import graph, projects, stacks

UNSURE = "another project's stacks are not read"   # why of an OFF stack that one of them may need (its profile)


class Stacks(dict):
    """{name: Stack}, as brain.stacks.load gives them, less those of the projects of ``bad`` ({project: why})."""

    def __init__(self, reg: dict[str, stacks.Stack], bad: dict[str, str] | None = None):
        super().__init__(reg)
        self.bad = bad or {}


def load(root: Path | None = None) -> Stacks:
    """Every stack that can be read. Raises what a registry that does not load raises."""
    try:
        return Stacks(stacks.load(root))
    except Exception:  # noqa: BLE001 - whatever a hand-written declaration holds: read one by one, below
        read, bad = {}, {}
    for p in projects.load(root).values():
        try:
            read[p.name] = _of(p)
        except stacks.StackError as exc:
            bad[p.name] = str(exc)
        except Exception as exc:  # noqa: BLE001 - a number that is none, a folder on a share that does not answer
            bad[p.name] = f"project {p.name}: stacks: {type(exc).__name__}: {exc}"
    owners: dict[str, list[str]] = {}
    for name, mine in read.items():
        for s in mine:
            owners.setdefault(s, []).append(name)
    for s, names in owners.items():
        for name in names if len(names) > 1 else []:
            bad.setdefault(name, f"stack {s!r} is declared by {' and '.join(names)}")
    return Stacks({s: decl for name, mine in read.items() if name not in bad for s, decl in mine.items()}, bad)


def _of(p: projects.Project) -> dict[str, stacks.Stack]:
    """The stacks ``p`` declares, read as brain.stacks.load reads them, with its words for what is wrong (a test
    compares the two)."""
    decl = p.stacks
    if isinstance(decl, str):
        if not stacks._here(p.root):   # a project cloned elsewhere: its stacks are not run here
            return {}
        f = p.root / decl
        if not f.is_file():
            raise stacks.StackError(f"project {p.name}: stacks file {f} not found")
        try:
            decl = graph.load_yaml_file(f)
        except graph.unreadable() as exc:
            raise stacks.StackError(f"project {p.name}: stacks file {f} does not load: "
                                    f"{' '.join(str(exc).split())}") from None
    if not isinstance(decl or {}, dict):
        raise stacks.StackError(f"project {p.name}: stacks is a mapping or a file name")
    return {str(name): stacks._stack(str(name), p, d) for name, d in (decl or {}).items()}
