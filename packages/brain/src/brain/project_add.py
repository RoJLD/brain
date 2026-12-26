"""``brain project add``: a project registered in a brain's ``projects.yaml`` by a command, a plan then ``--apply``
(wi-brain-project-add; the personal-brain boundary design, the scope tree's ``--parent``). Three ways in:

- ``--read``: a project the brain reads and never writes, its entry ``title``, ``access: read``, ``parent`` and
  ``classes`` only (no root: brain.projects' read-only entries);
- ``--existing DIR``: a standalone instance registered without a copy, its entry a ``root`` relative to the
  registry's checkout (its main checkout when the registry is read from a worktree), the folder holding its graph
  store (``--store``, default ``notes/graph``);
- ``--template T --dir DIR``: a new project's brain written by ``brain init DIR --template T --name NAME`` (its own
  step, run and logged), then registered like ``--existing``;
- ``--tracked [--repo DIR]...``: a project whose tracking lives in this brain and whose code lives elsewhere
  (wi-brain-tracking-in-brain): its folder ``projects/NAME/`` is written here, never over a file (``graph``, a new
  store by ``research_graph init``, ``decisions.md`` and ``journal.md``), and its entry shares this brain's root
  (``root: .``), declares that store, journal and decision log, and names each ``--repo`` under ``repos``. The code
  repo holds no backlog, journal or decision: it can be opened without a second copy.

When the brain has a notes home (``config.json`` ``knowledge``, or a ``kind: knowledge`` entry: brain.knowledge),
the plan also writes the project's map there, ``maps/<name>.md`` (``scope: [name]``), never over a file
(wi-brain-project-add-notes); ``--no-notes`` leaves it out. An optional step: when it cannot be written, the entry
stays and the line says why.

``--parent NODE`` places it in the scope tree (a container of ``scopes.yaml``, such as a sphere ``brain init
--examples`` writes, or a project), ``--floor CLASS`` marks it with ``classes: {floor: CLASS}`` (a private project's
names join ``public.deny.repos`` when ``public.deny_from_tree`` is on), ``--title`` gives its one line.

**The qualification** (spec-brain-product-lifecycle 3.10, LC-1): five questions, each a setting of the Brain, asked
by the plan (each one unanswered is named with its option) or in the terminal with ``--interactive`` (once the
options are checked), never by a model. Their answers go to the entry's ``lifecycle`` (an instance or a template's
project; a read-only entry holds none, its criticity ``--floor`` only):

1. the purpose and the audience: ``--profile`` (:data:`brain.projects.LIFECYCLE_PROFILES`) -> ``lifecycle.profile``;
2. what it produces: ``--kind K`` (repeatable, ids of the typology catalog, brain typologies) ->
   ``lifecycle.typologies`` (its items' clauses of done);
3. its stage, the entry point: ``--stage S`` (a lifecycle stage, or a standards stage read as one: mvp -> build) ->
   ``lifecycle.stage``, with ``since`` the local day it is written; with ``--template``, ``brain init --stage`` takes
   the standards stage it reads back as (build -> mvp, launch -> v1, grow -> scale; none: its default);
4. its criticity: ``--floor CLASS`` -> ``classes.floor`` (the class floor of its node);
5. who works on it: ``--team`` (with ``--template``: the new brain is a team's, ``brain init --kind team``; an
   instance keeps the ``identity.kind`` of its own config.json, shown).

The plan shows the entry, where it is written and what the tree and the generated deny list gain; nothing is written
without ``--apply``. Before writing, the registry as it would be is checked by the same checks ``brain check`` runs
(brain.projects.check, brain.scopes.check): an error they would add refuses the write, one already there is left to
``brain check``. The entry is appended to the end of ``projects.yaml``, its comments and order kept. Each write is
logged as the owner's step in ``<BRAIN_HOME>/ledger/setup-<month>.jsonl`` (brain.firstrun's ledger: the command, its
exit code, its duration and what it wrote).

The registry acted on is the brain at ``--root``, else ``$BRAIN_PROJECTS``, else the nearest folder above the current
one that holds a ``projects.yaml``: never the pointer's brain from another folder, and its config.json and
scopes.yaml are read beside it (:func:`this_brain`). A brain's own registry is changed by a branch and a PR of that
brain, as any edit of it: the command writes in the checkout it runs in.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

from . import config, graph, knowledge, paths, projectids, projects, publishednames, scopes, typologies

NAME = projectids.ID   # an id of the tree: kebab-case from a letter, 2 to 40 characters (never read as a number)
# the name 0.5.1 took, and this one takes unless config.json projects.ids_strict: kebab-case from a letter, any length
LOOSE_NAME = re.compile(r"[a-z][a-z0-9-]*\Z")
STORE = projects.DEFAULTS["stores"][0]
VIA = "project-add"
TRACKED = "projects"   # with --tracked: the folder of this brain that holds each such project's tracking, by name
JOURNAL = """# Journal

One dated entry per working day, append-only: a past entry is never changed (`brain --project {name} journal add`).
Decisions go to `{folder}/decisions.md` (`brain --project {name} adr new`), the work to `{folder}/graph`.
"""


class AddError(ValueError):
    """An answer the command cannot take: nothing is planned or written (exit 2)."""


@dataclass
class Plan:
    name: str
    registry: Path
    entry: dict
    init: list[str] | None = None     # brain init's step, with --template
    tracked: str = ""                 # with --tracked: its folder in this brain, relative to it (projects/NAME)
    new_terms: list[str] | None = None   # what public.deny.repos gains, when public.deny_from_tree is on
    notes_home: Path | None = None    # the notes home the project's map goes to (brain.knowledge)
    notes: knowledge.Step | None = None   # its map there: write, or keep when there
    notes_why: str = ""               # why no map is planned
    who: str = ""                     # qualification 5: who works on it, as the plan says it
    common: list[str] = field(default_factory=list)   # the warnings on a name that is a common word (publishednames)

    def text(self) -> str:
        return block(self.name, self.entry)


def block(name: str, entry: dict) -> str:
    """The entry as appended to projects.yaml: a block mapping, keys in the order given."""
    return yaml.safe_dump({name: entry}, sort_keys=False, allow_unicode=True, width=120, default_flow_style=False)


def registry_of(root: Path | None) -> Path:
    """The registry acted on: ``projects.yaml`` at --root when it is given, else $BRAIN_PROJECTS, else the nearest
    ``projects.yaml`` above the current folder; AddError when there is none (brain init writes it)."""
    env = os.environ.get("BRAIN_PROJECTS")
    if root:
        f = Path(root).resolve() / projects.REGISTRY
    elif env:
        f = Path(env).expanduser().resolve()
    else:
        start = Path.cwd().resolve()
        f = next((d / projects.REGISTRY for d in (start, *start.parents) if (d / projects.REGISTRY).is_file()),
                 start / projects.REGISTRY)
    if not f.is_file():
        raise AddError(f"no {projects.REGISTRY} at {f.parent} or above: brain init writes a brain's registry "
                       "(--root names the brain)")
    return f


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(str(a.resolve())) == os.path.normcase(str(b.resolve()))


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
    except ValueError:
        return False
    return True


def relative_root(folder: Path, registry: Path) -> str:
    """The folder as the entry's root, with forward slashes: relative to the registry's main checkout (the registry
    outlives a worktree it is edited in), checked to resolve back to the folder from the registry's own checkout as
    brain.projects reads it (a worktree's own path first); absolute when no relative path does (another drive, a
    sibling worktree of the same name). AddError for a folder inside the worktree: it goes with the worktree."""
    here, folder = registry.parent.resolve(), folder.resolve()
    main = paths.main_checkout(here)
    main = main.resolve() if main else here
    if not _same(main, here) and _inside(folder, here):
        raise AddError(f"{folder} is inside the worktree {here}, removed with it: register it from the main checkout")
    try:
        rel = Path(os.path.relpath(folder, main)).as_posix()
    except ValueError:   # another drive (Windows)
        return folder.as_posix()
    want = folder if folder.exists() else None
    return rel if want is None or _same(projects._resolve_root(rel, here), want) else folder.as_posix()


def _raw(registry: Path) -> dict:
    try:
        data = graph.load_yaml(_text(registry)) or {}
    except (yaml.YAMLError, OSError, ValueError) as exc:   # said, never written over
        raise AddError(f"{registry}: not readable YAML ({exc}); brain check says why") from None
    if not isinstance(data, dict):
        raise AddError(f"{registry} is a {type(data).__name__}, not a mapping")
    return data


def _check_name(name: str, registry: Path, cfg: config.Config) -> None:
    """A new project's name: kebab-case from a letter, not the tree's root, not registered, not a container's id.
    Under config.json ``projects.ids_strict`` (off by default: 0.5.1's rule), also 2 to 40 characters and never a name
    another node holds as an alias (brain.projectids)."""
    ids = projects.option(cfg.data, projects.IDS_STRICT)
    if ids and not NAME.match(name):
        raise AddError(f"{name!r}: a project's name is an id of the scope tree, kebab-case from a letter "
                       "(a-z, 0-9, -), 2 to 40 characters, frozen at birth (config.json projects.ids_strict)")
    if not LOOSE_NAME.match(name):
        raise AddError(f"{name!r}: a project's name is an id of the scope tree, kebab-case from a letter "
                       "(a-z, 0-9, -)")
    if name == scopes.GLOBAL:
        raise AddError(f"{name!r} is the tree's root")
    if name in {str(k) for k in _raw(registry)}:
        raise AddError(f"{name} is registered already in {registry} (an existing entry changes by an edit and a PR)")
    if name in scopes.nodes_of(cfg):
        raise AddError(f"{name} is a container of the scope tree already (ids are unique across projects and "
                       "containers)")
    held = projectids.taken(_raw(registry), scopes.nodes_of(cfg)).get(name) if ids else None
    if held:   # an alias: the id or alias of a project that was, never reused (brain.projectids)
        raise AddError(f"{name} is {held} already (an id or an alias is never reused: pick another id)")


def _check_folder(folder: Path, store: str, registry: Path) -> None:
    if not folder.is_dir():
        raise AddError(f"--existing {folder}: no such folder")
    if not (folder / store).is_dir():
        raise AddError(f"--existing {folder}: no graph store at {store} (--store PATH names another; brain init "
                       f"{folder} writes a brain; --read registers a project the brain only reads)")
    for p in projects.load(registry.parent).values():
        if _same(p.root, folder):
            raise AddError(f"--existing {folder}: the root of {p.name} already (a second project at one root "
                           "declares its own stores: an edit of its entry)")


def lifecycle_of(args, cat: typologies.Catalog | None = None, today: str | None = None) -> dict:
    """The qualification's answers as the entry's ``lifecycle`` (questions 1 to 3): {} when none is answered. The
    kinds are ids of the typology catalog, the stage a lifecycle stage (a standards stage mapped to one); AddError
    names a value it does not take."""
    kinds = list(dict.fromkeys(getattr(args, "kinds", None) or []))
    profile, stage = getattr(args, "profile", None), getattr(args, "stage", None)
    if not (kinds or profile or stage):
        return {}
    cat = cat or typologies.load(config.load())
    lc: dict = {}
    for k in kinds:
        if not cat.known(k):
            raise AddError(f"--kind {k}: not in the typology catalog (brain typologies lists the kinds)")
    if kinds:
        lc["typologies"] = kinds
    if stage:
        mapped = cat.stage(stage)
        if mapped not in cat.stages:
            raise AddError(f"--stage {stage}: one of the lifecycle's stages ({', '.join(cat.stages)}) or the "
                           f"standards' ({', '.join(cat.standards_stages)})")
        lc["stage"] = mapped
        lc["since"] = today or date.today().isoformat()   # the local day, as every brain command dates
    if profile:
        if profile not in projects.LIFECYCLE_PROFILES:
            raise AddError(f"--profile {profile}: one of {', '.join(projects.LIFECYCLE_PROFILES)}")
        lc["profile"] = profile
    return lc


def tracked_folder(name: str) -> str:
    """Where a --tracked project's tracking lives in the brain that registers it, relative to it."""
    return f"{TRACKED}/{name}"


def entry_for(args, registry: Path, lifecycle: dict | None = None) -> dict:
    """The new entry from the options, keys in the registry's usual order."""
    e: dict = {}
    if args.read:
        if args.title:
            e["title"] = args.title
        e["access"] = "read"
    elif getattr(args, "tracked", False):
        folder = tracked_folder(args.name)
        e["root"] = "."
        if args.title:
            e["title"] = args.title
        e["stores"] = [f"{folder}/graph"]
        e["journal"] = f"{folder}/journal.md"
        e["decisions"] = f"{folder}/decisions.md"
        repos = [relative_root(Path(r), registry) for r in getattr(args, "repos", None) or []]
        if repos:
            e["repos"] = repos
    else:
        folder = Path(args.existing or args.dir)
        e["root"] = relative_root(folder, registry)
        if args.title:
            e["title"] = args.title
        if args.store and Path(args.store).as_posix() != STORE:
            e["stores"] = [Path(args.store).as_posix()]
    if args.parent:
        e["parent"] = args.parent
    if args.floor:
        e["classes"] = {"floor": args.floor}
    if lifecycle:
        e["lifecycle"] = dict(lifecycle)
    return e


@contextlib.contextmanager
def _env(**values):
    """Environment variables set (a value) or unset (None) for the block, then restored."""
    old = {k: os.environ.get(k) for k in values}
    try:
        for k, v in values.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def this_brain(registry: Path):
    """The brain being edited as every read of the command sees it: its folder first among the bases (its
    config.json, its scopes.yaml), its registry, whatever $CLAUDE_BRAIN_DIR, $BRAIN_PERSONAL, $BRAIN_CONFIG or
    $BRAIN_SCOPES name (another brain's: its tree is read from its own config.json's scopes, else scopes.yaml)."""
    return _env(CLAUDE_BRAIN_DIR=str(registry.parent), BRAIN_PROJECTS=str(registry), BRAIN_CONFIG=None,
                BRAIN_SCOPES=None)


def _registry_as(path: Path):
    """$BRAIN_PROJECTS set to ``path`` for the checks, then restored."""
    return _env(BRAIN_PROJECTS=str(path))


def _text(f: Path) -> str:
    with f.open(encoding="utf-8", newline="") as fh:   # its line endings kept
        return fh.read()


def _errors(registry: Path, cfg: config.Config) -> tuple[set[str], list[str]]:
    """What brain check would say of the registry at ``registry``: its errors and the generated deny terms."""
    with _registry_as(registry):
        errs = set(projects.check(cfg.root)) | set(scopes.check(cfg.root, cfg)[0])
        try:
            terms = scopes.private_terms(cfg)
        except (yaml.YAMLError, OSError, ValueError):   # a tree that cannot be read: its errors say why
            terms = []
    return errs, terms


def candidate(registry: Path, name: str, entry: dict) -> str:
    """The registry's text with the entry appended, in the file's own line endings; AddError when the text does not
    read back with the entry as given (a flow mapping, a document end marker: a hand edit then)."""
    text = _text(registry)
    nl = "\r\n" if "\r\n" in text else "\n"
    sep = "" if not text or text.endswith("\n") else nl
    out = text + sep + block(name, entry).replace("\n", nl)
    try:
        back = graph.load_yaml(out)
    except (yaml.YAMLError, ValueError):
        back = None
    if not isinstance(back, dict) or back.get(name) != entry:
        raise AddError(f"{registry}: an entry appended at its end does not read back (a flow mapping or a document "
                       "end marker): add it by hand")
    return out


def _write(f: Path, text: str) -> None:
    with f.open("w", encoding="utf-8", newline="") as fh:   # the line endings as given
        fh.write(text)


def checked(registry: Path, name: str, entry: dict, cfg: config.Config) -> list[str]:
    """The deny terms the entry adds when public.deny_from_tree is on; AddError naming the errors the entry would add
    to brain check's (those already there are left to brain check)."""
    before, terms_before = _errors(registry, cfg)
    text = candidate(registry, name, entry)
    tmp = registry.with_name(f".{registry.name}.{os.getpid()}.add")
    try:
        _write(tmp, text)
        after, terms_after = _errors(tmp, cfg)
    finally:
        tmp.unlink(missing_ok=True)
    after = {e.replace(str(tmp), str(registry)).replace(tmp.name, registry.name) for e in after}
    new = sorted(after - before)
    if new:
        raise AddError("the entry would add to brain check: " + "; ".join(new[:3])
                       + (f" (+{len(new) - 3})" if len(new) > 3 else ""))
    return sorted(set(terms_after) - set(terms_before), key=str.lower) if config.deny_from_tree(cfg) else []


def _check_options(args) -> None:
    """The options' combinations: one way in, --dir with --template only, no store for a read-only project."""
    if len([m for m in ("read", "existing", "template", "tracked") if getattr(args, m, None)]) != 1:
        raise AddError("one of --read, --existing DIR, --template T (with --dir DIR) or --tracked (with --repo DIR)")
    if getattr(args, "repos", None) and not getattr(args, "tracked", False):
        raise AddError("--repo goes with --tracked (the code of a project whose tracking lives in this brain)")
    if getattr(args, "tracked", False) and args.store:
        raise AddError(f"--store: a tracked project's store is {tracked_folder(args.name)}/graph")
    if args.template and not args.dir:
        raise AddError("--template T writes a new project's brain: --dir DIR names its folder")
    if args.dir and not args.template:
        raise AddError("--dir goes with --template (--existing DIR registers a folder that holds a brain)")
    if args.read and args.store:
        raise AddError("--store: a read-only project has no store")
    if args.floor and args.floor not in _classes():
        raise AddError(f"--floor {args.floor}: one of {', '.join(_classes())}")
    _check_qualification(args)


def _check_qualification(args) -> None:
    """The qualification's options where they apply: none on a read-only entry, --team on a new brain only."""
    answered = [f for f, v in (("--kind", getattr(args, "kinds", None)), ("--profile", getattr(args, "profile", None)),
                               ("--stage", getattr(args, "stage", None)), ("--team", getattr(args, "team", False)))
                if v]
    if args.read and answered:
        raise AddError(f"{', '.join(answered)}: a read-only project's entry holds title, access, parent and classes "
                       "only (its own sessions qualify it)")
    if getattr(args, "team", False) and getattr(args, "tracked", False):
        raise AddError("--team goes with --template (a new brain is a team's); a tracked project is this brain's "
                       "owner's")
    if getattr(args, "team", False) and not args.template:
        raise AddError("--team goes with --template (a new brain is a team's); an existing instance keeps the "
                       "identity.kind of its own config.json")


def _check_target(args, registry: Path) -> None:
    """The folder: an existing instance holds its store; a template's folder is new or empty, and the machine has its
    pointer already (brain init points a machine without one at the brain it writes: here the new project, not the
    brain that registers it)."""
    if args.existing:
        _check_folder(Path(args.existing), Path(args.store).as_posix() if args.store else STORE, registry)
    if getattr(args, "tracked", False):
        there = registry.parent / tracked_folder(args.name)
        if there.exists() and (not there.is_dir() or any(there.iterdir())):
            raise AddError(f"--tracked: {there} holds files already (nothing is written over: an entry for a "
                           "tracking that is there is an edit of the registry)")
        for r in getattr(args, "repos", None) or []:
            if _same(Path(r), registry.parent) or _inside(Path(r), registry.parent):
                raise AddError(f"--repo {r}: inside this brain; --repo names the project's code, outside it")
    if args.template and Path(args.dir).exists() and any(Path(args.dir).iterdir()):
        raise AddError(f"--dir {args.dir}: not empty (--existing registers a folder that holds a brain)")
    if args.template and paths.pointer_root() is None:
        raise AddError(f"--template: this machine has no pointer ({paths.personal_file()}): brain init would point "
                       "it at the new project; install this brain first (its installer, or brain init of it)")


def plan(args, registry: Path) -> Plan:
    """The plan for the registry, read as :func:`this_brain` sets it."""
    _check_options(args)
    cfg = config.load(registry.parent)
    _check_name(args.name, registry, cfg)
    _check_target(args, registry)
    cat = typologies.load(cfg)
    entry = entry_for(args, registry, lifecycle_of(args, cat))
    init = None
    if args.template:
        init = ["brain", "init", str(Path(args.dir)), "--template", args.template, "--name", args.name,
                "--owner", config.owner_of(registry.parent)]
        std = standards_stage((entry.get("lifecycle") or {}).get("stage"), cat)
        if std:   # the standards its template selects, at the stage the entry records
            init += ["--stage", std]
        if getattr(args, "team", False):
            init += ["--kind", "team"]
        terms = _template_terms(registry, args.name, entry, cfg)
    elif getattr(args, "tracked", False):   # its store is written at --apply: the placement checked on a stand-in
        terms = _template_terms(registry, args.name, entry, cfg)
    else:
        terms = checked(registry, args.name, entry, cfg)
    home, step, why = notes_step(args, cfg, registry)
    return Plan(args.name, registry, entry, init, tracked_folder(args.name) if getattr(args, "tracked", False) else "",
                terms, home, step, why, who_of(args),
                common=publishednames.warnings(cfg, [args.name, *projectids.other_names(entry), *(terms or [])]))


def standards_stage(stage: str | None, cat: typologies.Catalog) -> str | None:
    """The standards stage (brain init --stage) a lifecycle stage reads as, typologies.yaml standards_stages read
    back (build -> mvp, launch -> v1, grow -> scale): brain init's standards then agree with the entry's
    lifecycle.stage; None for a stage none maps to (mature, deliver...: brain init's default)."""
    if not stage:
        return None
    from . import init as init_mod
    return next((std for std, lc in cat.standards_stages.items() if lc == stage and std in init_mod.STAGES), None)


def who_of(args) -> str:
    """Qualification 5, who works on it: a new brain's kind (--team), else the identity.kind an instance's own
    config.json declares (read, never written); "" for a read-only project."""
    if args.template:
        return "a team (brain init --kind team)" if getattr(args, "team", False) else \
            "a person (brain init's default; --team for a team)"
    if getattr(args, "tracked", False):
        return "this brain's owner (its tracking is in this brain)"
    if not args.existing:
        return ""
    f = Path(args.existing) / config.FILE
    try:
        ident = json.loads(f.read_text(encoding="utf-8")).get("identity")
        kind = ident.get("kind") if isinstance(ident, dict) else None
    except (OSError, ValueError, AttributeError):
        kind = None
    return (f"{kind}, the identity.kind of its own {config.FILE}" if isinstance(kind, str) and kind
            else f"not declared (no identity.kind in {f}: its own brain says it)")


def notes_home(cfg: config.Config, registry: Path) -> Path | None:
    """Where the edited brain keeps its notes: ``knowledge.path`` of the config file beside its registry, else the
    first registry entry of kind knowledge. A config read from elsewhere ($BRAIN_PERSONAL, the pointer: when this
    brain holds no config file) is ignored, so a map never lands in another brain's notes."""
    if cfg.file is not None and _same(cfg.file.parent, registry.parent):
        home = knowledge.home(cfg)
    else:
        home = next(iter(projects.knowledge(registry.parent).values()), None)
    return Path(os.path.normpath(home)) if home is not None else None


def notes_step(args, cfg: config.Config, registry: Path) -> tuple[Path | None, knowledge.Step | None, str]:
    """The notes home, the project's map there (:func:`brain.knowledge.project_map`) and why there is none. An
    optional step: what it cannot read is its reason, never the command's failure."""
    if getattr(args, "no_notes", False):
        return None, None, "--no-notes"
    try:
        home = notes_home(cfg, registry)
        if home is None:
            return None, None, "this brain has no notes home (config.json knowledge, or a kind: knowledge entry)"
        if not home.is_dir():
            return home, None, f"the notes home {home} is no folder on this machine (brain notes init lays it out)"
        return home, knowledge.project_map(home, args.name, args.title or ""), ""
    except (OSError, UnicodeError, ValueError) as exc:
        return None, None, f"the notes home cannot be read ({exc})"


def _template_terms(registry: Path, name: str, entry: dict, cfg: config.Config) -> list[str]:
    """With --template the folder is written by brain init first: its root is checked then (an entry naming a store
    not there yet would read as an error of the plan); the plan checks the placement on a read-only stand-in."""
    stand_in = {k: v for k, v in entry.items() if k in projects.READ_ONLY_KEYS}
    stand_in["access"] = "read"
    return checked(registry, name, stand_in, cfg)


def _classes() -> tuple[str, ...]:
    from .classes import CLASSES
    return CLASSES


def render(p: Plan, apply: bool) -> list[str]:
    lines = [f"brain project add {p.name}: its entry in {p.registry}" + ("" if apply else " (plan: --apply writes it)")]
    if p.init:
        lines.append(f"  first: {' '.join(p.init)} --apply (a logged step: its own plan above)")
    if p.tracked:
        lines.append(f"  first: {p.tracked}/ in this brain, never over a file: graph (a new store, research_graph "
                     "init), decisions.md, journal.md")
        if not p.entry.get("repos"):
            lines.append("  its code: no repo named (--repo DIR names one: repos, read by brain audit)")
    lines += ["  " + line for line in p.text().rstrip("\n").splitlines()]
    where = p.entry.get("parent", scopes.GLOBAL)
    lines.append(f"  in the scope tree: under {where}" + (f", class floor {p.entry['classes']['floor']}"
                                                          if "classes" in p.entry else ""))
    if p.new_terms:
        lines.append(f"  public.deny.repos gains (public.deny_from_tree): {', '.join(p.new_terms)}")
    lines += [f"  warning: {line}" for line in p.common]
    lines += qualification_lines(p)
    stage = (p.entry.get("lifecycle") or {}).get("stage")
    if p.init and stage and "--stage" not in p.init:
        lines.append(f"  brain init's standards: its default stage ({stage} reads as no standards stage: "
                     "brain typologies)")
    lines.append(notes_line(p))
    return lines


def qualification_lines(p: Plan) -> list[str]:
    """The five questions of the qualification (spec-brain-product-lifecycle 3.10), each with its answer and where
    it goes, or the option that answers it; a read-only entry holds none."""
    floor = (p.entry.get("classes") or {}).get("floor")
    if p.entry.get("access") == "read":
        got = f"{floor} (classes.floor)" if floor else "not answered (--floor CLASS)"
        return [f"  qualification: a read-only project answers 4 only, its criticity: {got}; its own sessions answer "
                "the others"]
    lc = p.entry.get("lifecycle") or {}
    stage = f"{lc['stage']} (since {lc.get('since')})" if lc.get("stage") else ""
    rows = [("1 purpose and audience", "lifecycle.profile", lc.get("profile"),
             "--profile " + "|".join(projects.LIFECYCLE_PROFILES)),
            ("2 what it produces", "lifecycle.typologies", ", ".join(lc.get("typologies") or []),
             "--kind K (brain typologies)"),
            ("3 stage", "lifecycle.stage", stage, "--stage S (brain typologies)"),
            ("4 criticity", "classes.floor", floor, "--floor CLASS"),
            ("5 who works on it", "identity.kind", p.who, "--team, with --template")]
    out = ["  qualification (spec-brain-product-lifecycle 3.10; --interactive asks them):"]
    for q, key, got, flag in rows:
        out.append(f"    {q}: {got} ({key})" if got else f"    {q}: not answered ({flag})")
    return out


def ask(args, read=None, out=print) -> None:
    """--interactive: each question the options leave unanswered, asked in the terminal; an empty answer leaves it
    unanswered. ``read`` replaces the prompt (brain.firstrun.ASK, a test's)."""
    from . import firstrun
    read = read or firstrun.ASK
    out("brain project add: the qualification (an empty answer leaves a question unanswered)")
    if not args.read:
        if not getattr(args, "profile", None):
            args.profile = read(f"1 purpose and audience ({'|'.join(projects.LIFECYCLE_PROFILES)}): ").strip() or None
        if not getattr(args, "kinds", None):
            args.kinds = read("2 what it produces (ids of brain typologies, comma-separated): ").replace(
                ",", " ").split() or None
        if not getattr(args, "stage", None):
            args.stage = read("3 stage (explore, build, launch...; or prototype, mvp, v1, scale): ").strip() or None
    if not args.floor:
        args.floor = read(f"4 criticity, its class floor ({'|'.join(_classes())}): ").strip() or None
    if args.template and not getattr(args, "team", False):
        args.team = read("5 who works on it: a person or a team? [person/team] ").strip().lower() in ("team", "t")


NO_TERMINAL = ("brain project add: --interactive needs a terminal; --profile, --kind, --stage, --floor and --team "
               "answer the same questions")


def interactive(args, read=None) -> int:
    """--interactive once the options are checked: the questions asked (:func:`ask`), 0; 2 without a terminal, an
    input that ends (stdin from NUL or /dev/null, where isatty may say True) read as none, or a cancel."""
    from . import firstrun
    if not firstrun.tty():
        print(NO_TERMINAL)
        return 2
    try:
        ask(args, read)
    except EOFError:
        print()
        print(NO_TERMINAL + " (its input ended)")
        return 2
    except KeyboardInterrupt:
        print()
        print("brain project add: cancelled, nothing written")
        return 2
    return 0


def notes_line(p: Plan) -> str:
    if p.notes is None:
        return f"  in the notes home: no map ({p.notes_why})"
    verb = "kept as it is (there already)" if p.notes.action == "keep" else "written, never over a file"
    return f"  in the notes home {p.notes_home}: {p.notes.path}, the project's map (scope: {p.name}), {verb}"


def write_notes(p: Plan) -> str:
    """The project's map written in the notes home after the entry; the line that says what was done, or why not
    (an optional step: a failure never undoes the entry)."""
    if p.notes is None or p.notes.action != "write" or p.notes_home is None:
        return ""
    try:
        done = knowledge.apply(p.notes_home, [p.notes])
    except OSError as exc:
        return f"the notes home: {p.notes.path} not written ({exc}); the entry is registered: write it by hand"
    if done and done[0].startswith("kept"):   # written by someone else since the plan: theirs, kept as it is
        return f"the notes home: {p.notes.path} kept as it is (written since the plan) in {p.notes_home}"
    return f"the notes home: {done[0].strip()} in {p.notes_home}: commit it in the notes repo"


def write(p: Plan) -> None:
    _write(p.registry, candidate(p.registry, p.name, p.entry))


def log(registry: Path, words: list[str], code: int, seconds: float, output: str) -> Path:
    from . import firstrun
    return firstrun.log({"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "event": "setup-step",
                         "via": VIA, "by": config.owner_of(registry.parent), "command": firstrun.shown(words),
                         "cwd": str(registry.parent), "exit": code, "seconds": round(seconds, 2),
                         "output": output[-firstrun.OUTPUT_MAX:]})


def words_of(args) -> list[str]:
    """The command as the owner typed it, for the ledger."""
    w = ["brain", "project", "add", args.name]
    for flag, value in (("--existing", args.existing), ("--template", args.template), ("--dir", args.dir),
                        ("--store", args.store), ("--parent", args.parent), ("--floor", args.floor),
                        ("--title", args.title), ("--profile", getattr(args, "profile", None)),
                        ("--stage", getattr(args, "stage", None))):
        if value:
            w += [flag, str(value)]
    w += [x for k in getattr(args, "kinds", None) or [] for x in ("--kind", k)]
    w += [x for r in getattr(args, "repos", None) or [] for x in ("--repo", str(r))]
    return (w + (["--read"] if args.read else []) + (["--tracked"] if getattr(args, "tracked", False) else [])
            + (["--team"] if getattr(args, "team", False) else [])
            + (["--no-notes"] if getattr(args, "no_notes", False) else []) + ["--apply"])


def main(args) -> int:
    t0 = time.monotonic()
    if getattr(args, "project", None):
        print("brain project add: --project is not taken here: --root names the brain whose registry it writes")
        return 2
    try:
        registry = registry_of(getattr(args, "root", None))
        with this_brain(registry):
            if getattr(args, "interactive", False):
                plan(args, registry)   # the options checked first: nothing is asked to be refused then
                code = interactive(args)
                if code:
                    return code
            p = plan(args, registry)
    except AddError as exc:
        print(f"brain project add: {exc}")
        return 2
    if p.init and not args.apply:
        from . import cli
        code = cli.main(p.init[1:])   # brain init's own plan, written nowhere
        if code:
            print(f"brain project add: brain init's plan exited {code}: nothing would be registered")
            return code
    print("\n".join(render(p, args.apply)))
    if not args.apply:
        return 0
    if p.init and not _init(p, args):
        return 2
    if p.tracked and not _track(p):
        return 2
    with this_brain(registry):
        try:
            write(p)
        except AddError as exc:
            print(f"brain project add: {exc}")
            return 2
        noted = write_notes(p)
        f = log(p.registry, words_of(args), 0, time.monotonic() - t0,
                p.text() + notes_line(p).strip() + "\n" + (noted + "\n" if noted else ""))
    print(f"wrote {p.name} in {p.registry}; logged in {f}; then brain sync and brain check (a PR of this brain)")
    if noted:
        print(noted)
    return 0


def _track(p: Plan) -> bool:
    """--tracked's folder written in this brain, then the entry checked against it: the store (research_graph init
    with the project's layout: its views beside it, its own decision log, then this brain's default schema over the
    one it wrote, as brain init does), then its journal. False when the store cannot be made or the entry then adds an
    error to brain check (what is written stays: the line says so)."""
    from . import init as init_mod
    root = p.registry.parent
    folder = root / p.tracked
    with this_brain(p.registry):
        owner = config.owner_of(root)
        rc = graph.research_graph(root, folder / "graph", "--views", p.tracked, "--decisions",
                                  f"{p.tracked}/decisions.md", "init", "--owner", " ".join(owner.split()))
        if rc:
            print(f"brain project add: research_graph init exited {rc} for {folder / 'graph'}: nothing registered")
            return False
        (folder / "graph" / "schema.yaml").write_text(init_mod.schema_text("default", owner), encoding="utf-8",
                                                      newline="\n")
        journal = folder / "journal.md"
        if not journal.exists():
            journal.write_text(JOURNAL.format(name=p.name, folder=p.tracked), encoding="utf-8", newline="\n")
        try:
            p.new_terms = checked(p.registry, p.name, p.entry, config.load(root))
        except AddError as exc:
            print(f"brain project add: {exc} ({folder} is written; fix what it names, then add the entry by an "
                  "edit of the registry)")
            return False
    return True


def _init(p: Plan, args) -> bool:
    """brain init's step, run and logged, then the entry checked against the folder it wrote; False when either
    fails (the plan's note says what is left)."""
    from . import firstrun
    with this_brain(p.registry):
        by = config.owner_of(p.registry.parent)
    res = firstrun.run([*p.init, "--apply"], p.registry.parent, by=by)
    print(res["output"])
    if res["exit"] != 0:
        print(f"brain project add: brain init exited {res['exit']}: nothing registered")
        return False
    with this_brain(p.registry):
        try:
            p.new_terms = checked(p.registry, p.name, p.entry, config.load(p.registry.parent))
        except AddError as exc:
            print(f"brain project add: {exc} (the brain at {args.dir} is written; register it with --existing)")
            return False
    return True
