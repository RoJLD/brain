#!/usr/bin/env python3
"""The version PR's check (docs/release.md): CI's ``release-check`` job, or by hand from a checkout.

A pull request is a version PR when either distribution's ``__version__`` is not the last tag's. On any other, only the
changelog fragments are checked (below). On a version PR, it fails when:

- a registered schema (:data:`SCHEMAS`) moved since the last tag (changed, except an additive change of a JSON schema
  of :data:`ADDITIVE`: :func:`additive`) and this version's section of
  ``packages/brain/CHANGELOG.md`` has no ``### Upgrade`` with something in it: an upgrade that needs a step and does
  not say so is how a brain breaks on its owner's machine (``brain update`` prints that section);
- the version is not coherent: both ``__version__``, the research-graph pin, the hooks' ``brain_version``, a dated
  section in both CHANGELOGs. CI's ``release-tag`` job checks part of this too, but only once the tag exists;
- the brain's section heading names no theme after its date (``## X.Y.Z — YYYY-MM-DD — theme``);
- its ``### Upgrade`` does not number each of the standard steps (:data:`STANDARD_STEPS`), which every release asks
  of an owner and ``brain update`` prints;
- the version policy (docs/release.md, « The version policy ») is broken by a patch, a version whose X.Y is the last
  tag's: a registered schema moved since that tag, or its ``### Upgrade`` numbers a step that is not one of the
  standard steps (:data:`STANDARD_STEPS`, by the bold title that opens the step). Such a release is a minor one.
  From a tag 1.0.0 or later (:func:`stable`; « After 1.0 », ROAD-5), an additive change is a minor and a change that
  breaks a brain a major: a patch fails on a registered schema that changed at all (grown by an optional key, a new
  format, a node type included), a patch or a minor on a schema that narrows (:func:`narrowings`, by
  brain.schemadiff, the installed engine's or this checkout's; the templates ``brain init`` writes once by their
  lines) or an Upgrade step beyond the standard ones;
- either CHANGELOG's section repeats an entry an earlier section of it released: a fix that cannot wait, released from
  ``release/X.Y``, and left in main's ``## Unreleased`` when that branch merged back (by its text; a « No change »
  line and the ``### Upgrade`` steps repeat by design and are not compared);
- with ``--store DIR`` (the graph store that plans the releases, a brain's ``notes/graph``): the closure rule, the
  wave this version names (a milestone of kind wave, ``props.release``) still holds an open item that is neither
  carried to a later wave (``props.carried_to``) nor dropped, or is not reached yet (``brain wave close``,
  brain.waves). That one check imports brain and research_graph from this checkout (``packages/brain/src``, ``src``)
  and needs PyYAML. The last tag tells which wave this version ships when a wave was reached without
  ``props.shipped_as`` (by hand, or by an engine up to 0.5.0): the one labelled the tag's release shipped as itself,
  one reached after it ships as this version (brain.waveclose.as_tagged). A store with no wave of this version passes
  it, unless the wave before it, reached without ``props.shipped_as``, could have shipped as this version and the
  tag does not tell (refused: record it). Its line names the wave it checked, and how when that wave ships under
  another number (the jump, its ``props.shipped_as``, or the tag);
- the brain the last tag's engine wrote is not frozen under ``packages/brain/tests/fixtures/stores/<tag>/``
  (``installer/freeze_store.py <tag>``; :func:`old_store`): the release's tests run every store-reading command on it.

On any PR, a version PR or not, it fails on a malformed changelog fragment, a ``## Unreleased`` section, a standard
step that the pending Upgrade fragments ask twice (:func:`standard_step_copies`), and a fragment line that repeats an
ADR's title or id of the records (changelog.py's ``adr_titles``: skipped, with a note, where the brain package or its
records store is not reachable, as in CI).

``--preview`` is the release preview (CI's advisory ``release-preview`` job, wi-brain-release-preview): on any PR, the
version policy applied as if the next release were a patch of the last tag, to the registered schemas that moved since
it and to the pending Upgrade fragments' steps beyond the standard ones; it says whether the next release would be a
minor one and, with ``--base``, which of the reasons this branch carries, appends that to ``--summary`` (default
$GITHUB_STEP_SUMMARY) and exits 0 whatever it says (2 when it cannot tell). ``--ref REF`` previews that commit
instead of the working tree (read with git), ``--json`` prints it as data with the first commit that brought each
reason (brain wave check and brain next read it: brain.nextrelease, wi-brain-wave-version-forecast). From a tag
1.0.0 on it judges by « After 1.0 », as release-check does: a schema that only adds makes a minor, one that narrows
or an Upgrade step beyond the standard ones a major (``kind`` ``major``, wi-brain-release-preview-after-1-0).

Standard library only (``--store``'s check aside, and after 1.0 the narrowing of a store's ``schema.yaml``, which
reads it with PyYAML and errs towards a major without it), and the working tree is what is read: the job runs before any
install, and it can be run before committing. Exit 0 when it passes or there is nothing to check, 1 when it fails, 2
when it cannot tell (no tag, no git, a --store that cannot be read: no ``nodes/``, YAML that does not parse, no
PyYAML; on any PR, a version PR or not).

    python packages/brain/installer/release_check.py [--repo DIR] [--against vX.Y.Z] [--store DIR]
    python packages/brain/installer/release_check.py --preview [--base origin/main] [--summary FILE]
    python packages/brain/installer/release_check.py --preview --ref origin/main --json
"""
from __future__ import annotations

import argparse
import ast
import importlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # changelog.py beside it, whoever loads this file

BRAIN = "packages/brain"
SRC = f"{BRAIN}/src/brain"
FIXTURES = f"{BRAIN}/tests/fixtures/formats"

# What a format's shape is written in, per format; a folder of FIXTURES must be a key here
# (tests/test_release_check.py), so a format registered there is checked here. permissions.yaml's keys are constants
# of brain.permissions; its schema (wi-brain-permissions-schema) describes them, kept in step by a test, so that a
# change of the format shows here and in brain schema diff.
# the project templates brain init writes from (wi-brain-project-templates), bases first
PROFILE_TEMPLATES = ("_project", "_software", "cli", "local-client", "service", "data-pipeline", "research")
# "store" is not a format with a fixture yet: what `brain init` wrote once and keeps afterwards, so that a brain never
# gets a change of these files by itself (0.2.5's Lesson type and merge=brain line).
SCHEMAS = {
    "ar": (f"{SRC}/schemas/ar.schema.json",),
    "config": (f"{SRC}/schemas/config.schema.json",),
    "ddr": (f"{SRC}/schemas/ddr.schema.json",),
    "event": (f"{SRC}/schemas/event.schema.json",),
    "members": (f"{SRC}/schemas/members.schema.json",),
    "readme": (f"{SRC}/schemas/readme.schema.json",),   # a repo's readme.yaml (brain.readme)
    "modules": (f"{SRC}/schemas/modules.schema.json",),   # an entry of a store's modules.yaml (brain.modulemap)
    "loops": (f"{SRC}/schemas/loops.schema.json",),   # a brain's loops.yaml (brain.loops)
    "shift": (f"{SRC}/schemas/shift.schema.json",),   # a shift's data, in or beside its sheet (brain.shiftsheet)
    "owner-card": (f"{SRC}/schemas/owner-card.schema.json",),   # the owner's card, notes/owner/card.yaml (brain.owner)
    "owner-dossier": (f"{SRC}/schemas/owner-dossier.schema.json",),   # a section of their dossier (brain.owner)
    "standards": (f"{SRC}/schemas/standards.schema.json",),   # a standards catalog (brain.standards)
    "sr": (f"{SRC}/schemas/sr.schema.json",),
    "status": (f"{SRC}/schemas/status.schema.json",),   # the status document brain doctor --json prints (brain.probe)
    "docgraph": (f"{SRC}/schemas/docgraph.schema.json",),   # a documentation graph, docgraph/v1 (brain.docgraph)
    "catalogue": (f"{SRC}/schemas/catalogue.schema.json",),   # a module catalogue, catalogue/v1 (brain.catalogue)
    "reference": (f"{SRC}/schemas/reference.schema.json",),   # a repo's docs/reference.yaml (brain.reference)
    "notes": (f"{SRC}/schemas/notes.schema.json",),   # a note's front matter in the notes home (brain.knowledge)
    "personas": (f"{SRC}/schemas/personas.schema.json",),   # a store's personas.yaml, its presets (brain.presets)
    "queue": (f"{SRC}/schemas/queue.schema.json",),   # the queue document brain queue --json prints (brain.queue)
    "focus": (f"{SRC}/schemas/focus.schema.json",),   # a line of the owner's focus ledger (brain.focus)
    "ack": (f"{SRC}/schemas/ack.schema.json",),   # a line of the acks ledger (brain.acks)
    "sample": (f"{SRC}/schemas/sample.schema.json",),   # a line of brain sample (brain.sample)
    "sample-hour": (f"{SRC}/schemas/sample-hour.schema.json",),   # an hour of the machine's history (brain.sampletick)
    "msg": (f"{SRC}/schemas/msg.schema.json",),   # a brain.msg/v1 line of a machine's stream (brain.msg)
    "brain-api": (f"{SRC}/schemas/brain-api.schema.json",),   # an answer of brain serve (brain.readapi)
    # what a lifecycle verb prints, brain release verify --json (brain.lifecycle)
    "lifecycle-report": (f"{SRC}/schemas/lifecycle-report.schema.json",),
    "machines": (f"{SRC}/schemas/machines.schema.json",),   # what brain machines --json prints (brain.machines)
    "stack-health": (f"{SRC}/schemas/stack-health.schema.json",),   # what brain health --json prints (brain.stacks)
    # the workspace document, brain workspace explain --json and its cache (brain.workspace)
    "workspace": (f"{SRC}/schemas/workspace.schema.json",),
    "packs": (f"{SRC}/templates/generic/packs.yaml",),
    "projects": (f"{SRC}/templates/generic/projects.yaml",),
    "template": (f"{SRC}/templates/generic/template.yaml",
                 # the project templates (wi-brain-project-templates): extends and append, bases first
                 *(f"{SRC}/templates/{t}/template.yaml" for t in PROFILE_TEMPLATES)),
    "permissions": (f"{SRC}/schemas/permissions.schema.json",),   # described, read by brain.permissions itself
    "scopes": (f"{SRC}/schemas/scopes.schema.json",),   # described, read by brain.scopes itself
    "store": ("src/research_graph/templates/schema.yaml", f"{SRC}/templates/schemas/default.yaml",
              f"{SRC}/templates/generic/boundary.yaml", f"{SRC}/templates/generic/gitattributes",
              # what a profile's template adds to the brain's boundary and its registry entry
              f"{SRC}/templates/_software/boundary-github.yaml",
              *(f"{SRC}/templates/{t}/standards.yaml" for t in PROFILE_TEMPLATES if not t.startswith("_"))),
}

# A schema of the engine named nowhere above is a format of its own file's name: a new format adds its schema file, and
# no line here that two pull requests would both write (wi-brain-engine-hot-files; registered() reads the folder of the
# repo it judges). An entry above is for a format made of other files, or whose file moved: its name is what the last
# tag knew it by (new_formats).
SCHEMA_DIR = f"{SRC}/schemas"
SCHEMA_SUFFIX = ".schema.json"


def own_schemas(names: list[str]) -> dict[str, tuple[str, ...]]:
    """{format name: its schema file} for the schema files among ``names``, the files of :data:`SCHEMA_DIR`."""
    return {n.removesuffix(SCHEMA_SUFFIX): (f"{SCHEMA_DIR}/{n}",) for n in sorted(names) if n.endswith(SCHEMA_SUFFIX)}


VERSIONS = {"research-graph": "src/research_graph/__init__.py", "brain": f"{SRC}/__init__.py"}
VERSION_RE = re.compile(r'__version__ = "([^"]+)"')
TAG_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
HEADING_RE = re.compile(r"^## (\d+\.\d+\.\d+)\b(.*)$")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
UPGRADE_RE = re.compile(r"^### Upgrade\b")
# A numbered step of ### Upgrade: at the start of a line, not indented (a sub-step or a continuation line is part of
# the step above it); its title is the bold text that opens it.
STEP_RE = re.compile(r"^\d+[.)]\s+(.*)$")
TITLE_RE = re.compile(r"^\*\*(.+?)\*\*")
# The steps every release asks of an owner, whatever it changed (docs/release.md, « The standard steps »): the only ones
# a patch's ### Upgrade may number. Compared by title, case and a closing ``.`` or ``:`` aside.
STANDARD_STEPS = ("Install the engine", "Restart the Claude Code sessions", "Refresh the public stamp")


class CannotTell(Exception):
    """git could not answer: the check neither passes nor fails on a guess."""


def git(repo: Path, *args: str) -> str:
    """git's stdout, stripped; :class:`CannotTell` on a failure."""
    try:
        # core.quotePath off: a path with a non-ASCII letter comes back as written, not quoted with octal escapes
        done = subprocess.run(["git", "-c", "core.quotePath=false", "-C", str(repo), *args], capture_output=True,
                              text=True, encoding="utf-8",
                              errors="replace", check=False)
    except OSError as exc:
        raise CannotTell(f"git cannot run: {exc}") from exc
    if done.returncode:
        raise CannotTell(f"git {' '.join(args)}: {done.stderr.strip() or f'exit {done.returncode}'}")
    return done.stdout.strip()


def last_tag(repo: Path, ref: str = "") -> str:
    """The last tag before HEAD (or ``ref``), as CI's compat-prev job finds it."""
    return git(repo, "describe", "--tags", "--abbrev=0", "--match", "v*", ref or "HEAD")


def registered(repo: Path, ref: str = "") -> dict[str, tuple[str, ...]]:
    """{format name: its schema files}: :data:`SCHEMAS`, then each file of :data:`SCHEMA_DIR` it does not name, in the
    checkout ``repo`` or at the commit ``ref`` (:func:`own_schemas`)."""
    named = {path for group in SCHEMAS.values() for path in group}
    own = {name: group for name, group in own_schemas(schema_files(repo, ref)).items()
           if name not in SCHEMAS and group[0] not in named}
    return {**SCHEMAS, **own}


def schema_files(repo: Path, ref: str = "") -> list[str]:
    """The names of the files of :data:`SCHEMA_DIR`, in the checkout or at the commit ``ref``."""
    if ref:
        return [path.rpartition("/")[2] for path in
                git(repo, "ls-tree", "--name-only", ref, "--", f"{SCHEMA_DIR}/").splitlines()]
    folder = repo / SCHEMA_DIR
    return [p.name for p in folder.iterdir()] if folder.is_dir() else []


def changed_schemas(repo: Path, tag: str, ref: str = "") -> list[str]:
    """The registered schema files that differ between ``tag`` and the working tree (or the commit ``ref``), removed
    or renamed ones included."""
    paths = sorted({path for at in (ref, tag) for group in registered(repo, at).values() for path in group})
    return [line for line in git(repo, "diff", "--name-only", tag, *([ref] if ref else []), "--", *paths).splitlines()
            if line]


# The formats whose JSON schema may grow by an optional key in a patch (the owner, 2026-11-10,
# wi-brain-release-schema-additive): every file an older engine wrote stays valid under the new schema, so an owner
# has nothing to do. Only config.json's: a record schema (ar, ddr, sr, event) is read by the engines of other machines,
# which would refuse the new key in a record this one writes.
ADDITIVE = ("config", "permissions",   # permissions.yaml: one brain's file, an older engine notes a new key
            "docgraph",   # docgraph/v1, read tolerantly: an optional key within v1 is a patch (the owner, 2026-11-12)
            "catalogue")  # catalogue/v1, read by the same rule as docgraph/v1
# The keys of a JSON schema that only describe it: a change of them moves no format.
PROSE = ("description", "title", "$comment", "examples")


def additive(old, new) -> bool:
    """True when the JSON schema ``new`` only adds to ``old`` optional properties (in an object's ``properties``, none
    of them ``required``) or changes its prose (:data:`PROSE`): every document ``old`` accepts, ``new`` accepts.
    Any other change (a property removed, a keyword added, removed or changed: a type, an enum, a bound, a pattern,
    ``additionalProperties``, ``required``, a list reordered) is not additive: the comparison errs towards a minor
    version. A scalar keeps its type too (``false`` is not ``0``)."""
    if isinstance(old, dict) and isinstance(new, dict):
        keys = (set(old) | set(new)) - set(PROSE)
        return all(key in old and key in new and _key_additive(key, old[key], new[key], new) for key in keys)
    if isinstance(old, list) and isinstance(new, list):
        return len(old) == len(new) and all(additive(a, b) for a, b in zip(old, new))
    return type(old) is type(new) and old == new


def _key_additive(key: str, old, new, schema: dict) -> bool:
    """One key of a schema object, kept by both sides: ``properties`` may gain optional ones (none in ``schema``'s
    ``required``), every other key compares whole."""
    if key != "properties" or not (isinstance(old, dict) and isinstance(new, dict)):
        return additive(old, new)
    added = set(new) - set(old)
    return (set(old) <= set(new) and not added & set(schema.get("required") or [])
            and all(additive(old[k], new[k]) for k in old))


def _at_tag(repo: Path, tag: str, path: str) -> bool:
    """Whether ``path`` exists in ``tag``'s tree."""
    try:
        git(repo, "cat-file", "-e", f"{tag}:{path}")
        return True
    except CannotTell:
        return False


REGISTRY = f"{BRAIN}/installer/release_check.py"


def _registry_at(repo: Path, tag: str) -> dict[str, bool] | None:
    """{format name: whether ``tag`` gave it schema files} from the literal :data:`SCHEMAS` of that tag's own copy of
    this file, and from its schema files (:func:`own_schemas`); None when it cannot tell (no such file, or no literal
    SCHEMAS in it)."""
    try:
        tree = ast.parse(git(repo, "show", f"{tag}:{REGISTRY}"))
    except (CannotTell, SyntaxError, ValueError):
        return None
    for node in tree.body:
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict)
                and any(isinstance(t, ast.Name) and t.id == "SCHEMAS" for t in node.targets)):
            literal = {k.value: not (isinstance(v, (ast.Tuple, ast.List)) and not v.elts)
                       for k, v in zip(node.value.keys, node.value.values, strict=False)
                       if isinstance(k, ast.Constant) and isinstance(k.value, str)}
            return {**dict.fromkeys(own_schemas(schema_files(repo, tag)), True), **literal}
    return None


def formats_at(repo: Path, tag: str) -> set[str] | None:
    """The format names ``tag`` registered (:func:`_registry_at`); None when it cannot tell."""
    found = _registry_at(repo, tag)
    return None if found is None else set(found)


def new_formats(repo: Path, tag: str, ref: str = "") -> set[str]:
    """The formats this version adds a schema to: a name ``tag`` did not register (:func:`formats_at`), or one it
    registered with no schema file (permissions.yaml until wi-brain-permissions-schema), none of whose files exists at
    ``tag``. No brain holds a file of a new format yet and an older engine never reads it; a first schema of a
    format describes it and changes no reader. Either asks nothing of an owner (the owner's decision of 2026-11-10,
    wi-brain-release-schema-additive). A format the tag registered whose files are renamed is not new: it moves.
    When the tag's registry cannot be read, no format is new."""
    known = _registry_at(repo, tag)
    if known is None:
        return set()
    return {name for name, group in registered(repo, ref).items() if group and not known.get(name, False)
            and all(exists(repo, p, ref) and not _at_tag(repo, tag, p) for p in group)}


def growing() -> set[str]:
    """The schema files that may grow by optional keys in a patch (:data:`ADDITIVE`'s JSON ones)."""
    return {path for name in ADDITIVE for path in SCHEMAS[name] if path.endswith(".json")}


def moved_schemas(repo: Path, tag: str, changed: list[str], ref: str = "") -> tuple[list[str], list[str]]:
    """(moved, additive): the changed schema files split into those whose format moves and those that only grew:
    by optional keys (:data:`ADDITIVE`, :func:`additive`), or as a whole new format (:func:`new_formats`). Any other
    file new or gone since ``tag``, or unreadable as JSON, moves."""
    grows = growing()
    added = {path for name in new_formats(repo, tag, ref) for path in registered(repo, ref)[name]}
    moved, grown = [], []
    for path in changed:
        if path in added:
            grown.append(path)
            continue
        if path in grows:
            try:
                if additive(json.loads(git(repo, "show", f"{tag}:{path}")), json.loads(read(repo, path, ref))):
                    grown.append(path)
                    continue
            except (CannotTell, ValueError):
                pass
        moved.append(path)
    return moved, grown


def read(repo: Path, path: str, ref: str = "") -> str:
    """A file of the checkout (or of the commit ``ref``, the working tree left alone); empty when it cannot be read,
    which the checks that need it report as what is missing."""
    if ref:
        try:
            return git(repo, "show", f"{ref}:{path}")
        except CannotTell:
            return ""
    try:
        return (repo / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def exists(repo: Path, path: str, ref: str = "") -> bool:
    """Whether the checkout (or the commit ``ref``) holds ``path``."""
    return _at_tag(repo, ref, path) if ref else (repo / path).exists()


def version_in(repo: Path, path: str, ref: str = "") -> str:
    """The ``__version__`` of that file, or ''."""
    match = VERSION_RE.search(read(repo, path, ref))
    return match.group(1) if match else ""


def heading(changelog: str, version: str) -> str | None:
    """The rest of the line of ``version``'s section heading, or None without one."""
    for line in changelog.splitlines():
        match = HEADING_RE.match(line)
        if match and match.group(1) == version:
            return match.group(2)
    return None


def upgrade_section(changelog: str, version: str) -> str | None:
    """What ``version``'s ``### Upgrade`` says, up to the next heading of that level or above; None without one."""
    lines: list[str] = []
    in_version = in_upgrade = found = False
    for line in changelog.splitlines():
        if line.startswith("## "):
            match = HEADING_RE.match(line)
            in_version = bool(match and match.group(1) == version)
            in_upgrade = False
        elif line.startswith("### "):
            in_upgrade = in_version and bool(UPGRADE_RE.match(line))
            found = found or in_upgrade
        elif in_upgrade:
            lines.append(line)
    return "\n".join(lines).strip() if found else None


def entries(changelog: str) -> dict[str, list[str]]:
    """The bullets of each version's section, by version: a bullet is a line opening with ``- `` and its indented
    continuation lines, its whitespace collapsed. ``## Unreleased`` is not a version and is left out, and so is each
    ``### Upgrade``, which numbers the standard steps every time."""
    found: dict[str, list[str]] = {}
    current: list[str] | None = None
    bullet: list[str] | None = None
    in_upgrade = False
    for line in changelog.splitlines():
        if line.startswith("## "):
            match = HEADING_RE.match(line)
            current = found.setdefault(match.group(1), []) if match else None
            bullet, in_upgrade = None, False
        elif line.startswith("### "):
            bullet, in_upgrade = None, bool(UPGRADE_RE.match(line))
        elif current is not None and not in_upgrade and line.startswith("- "):
            bullet = [line[2:]]
            current.append("")
        elif bullet is not None and line[:1] in (" ", "\t") and line.strip():
            bullet.append(line)
        else:
            bullet = None
        if bullet is not None and current is not None:
            current[-1] = " ".join(" ".join(bullet).split())
    return found


def entries_already_released(changelog: str, version: str) -> list[tuple[str, str]]:
    """(entry, the version that released it) for each bullet of ``version``'s section that an earlier section holds:
    a fix released by a patch from ``release/X.Y`` and left in main's ``## Unreleased`` by the merge back.

    Compared by their text, whitespace aside: an entry reworded on the way is the version PR's author to see. A line
    opening with « No change » is the one-line section of a distribution with nothing new, the same each time, and is
    never a repeat."""
    sections = entries(changelog)
    earlier = {entry: other for other, bullets in sections.items() if other != version for entry in bullets}
    return [(entry, earlier[entry]) for entry in sections.get(version, [])
            if entry in earlier and not entry.casefold().startswith("no change")]


def theme(rest: str) -> str:
    """The theme a section heading names after its date (``## X.Y.Z — YYYY-MM-DD — theme``), or '': what follows the
    date, the punctuation around it left out, and only when it has a letter or a digit (``(2026-11-16)`` names none)."""
    match = DATE_RE.search(rest)
    said = rest[match.end():].strip(" \t—–-:,;.…()[]«»\"'") if match else ""
    return said if re.search(r"\w", said) else ""


def _title(text: str) -> str:
    return text.strip().rstrip(".:").strip().casefold()


def _step_titles(upgrade: str) -> list[str]:
    """The bold titles of an ``### Upgrade``'s numbered steps, compared form; '' for a step without one."""
    titles = []
    for line in upgrade.splitlines():
        step = STEP_RE.match(line)
        if step:
            title = TITLE_RE.match(step.group(1))
            titles.append(_title(title.group(1)) if title else "")
    return titles


def standard_steps_missing(upgrade: str) -> list[str]:
    """The standard steps an ``### Upgrade`` does not number, in their order; [] when it numbers each."""
    found = set(_step_titles(upgrade))
    return [step for step in STANDARD_STEPS if _title(step) not in found]


def steps_beyond_standard(upgrade: str) -> list[str]:
    """The numbered steps of an ``### Upgrade`` that are not standard steps, as their lines; [] when there are none."""
    standard = {_title(step) for step in STANDARD_STEPS}
    beyond = []
    for line in upgrade.splitlines():
        step = STEP_RE.match(line)
        if not step:
            continue
        title = TITLE_RE.match(step.group(1))
        if not title or _title(title.group(1)) not in standard:
            beyond.append(line.strip())
    return beyond


def is_patch(tag: str, version: str) -> bool:
    """Whether ``version`` moves only the last number of ``tag``: X.Y the same, Z after it."""
    now, before = TAG_RE.match(version), TAG_RE.match(tag)
    if not (now and before):
        return False
    (x, y, z), (px, py, pz) = map(int, now.groups()), map(int, before.groups())
    return (x, y) == (px, py) and z > pz


def bump(tag: str, version: str) -> str:
    """Which number ``version`` moves from ``tag``: ``major`` (X), ``minor`` (Y, X the same) or ``patch`` (Z, X.Y the
    same); '' when either is not X.Y.Z or the version is not after the tag."""
    now, before = TAG_RE.match(version), TAG_RE.match(tag)
    if not (now and before):
        return ""
    (x, y, z), (px, py, pz) = map(int, now.groups()), map(int, before.groups())
    if x > px:
        return "major"
    if x == px and y > py:
        return "minor"
    return "patch" if (x, y) == (px, py) and z > pz else ""


def stable(tag: str) -> bool:
    """Whether the version policy after 1.0 judges a version of ``tag`` (ROAD-5, the owner's answer of 2026-11-17):
    the last tag is 1.0.0 or later. 1.0.0 itself, cut from a 0.Y tag, is judged by the policy before 1.0: a major
    holds anything."""
    match = TAG_RE.match(tag)
    return bool(match) and int(match.group(1)) >= 1


def _engine(repo: Path, name: str):
    """The engine's module ``brain.<name>``: the installed engine's when it has it (CI installs this checkout), else
    this checkout's source (``packages/brain/src`` and ``src`` for research_graph), added at the end of sys.path so
    that an engine already imported is never shadowed by another ``src`` folder. ImportError when neither has it."""
    try:
        return importlib.import_module(f"brain.{name}")
    except ImportError:
        for src in (repo / "src", (repo / SRC).parent):
            src = str(src.resolve())
            if src not in sys.path:
                sys.path.append(src)
        return importlib.import_module(f"brain.{name}")


def _yaml() -> bool:
    """Whether PyYAML can be imported: brain.schemadiff reads a store's schema.yaml with it."""
    return importlib.util.find_spec("yaml") is not None


def narrowings(repo: Path, tag: str, path: str, ref: str = "") -> list[str]:
    """What the registered schema file ``path`` refuses in the working tree (or the commit ``ref``) that it accepted
    at ``tag``: the change that breaks a brain, after 1.0 a major version's (ROAD-5); [] when it only adds (a new
    file, an optional key, a node type, a status, a value: a minor's).

    The schemas the engine's ``brain schema diff`` compares (JSON Schemas, a store's ``schema.yaml``) are judged by
    its narrowings (brain.schemadiff, the installed engine's, else this checkout's: :func:`_engine`); the templates
    ``brain init`` writes once (a template.yaml, a boundary, standards, gitattributes) by their lines, since their
    meaning cannot be compared: a line removed or changed narrows, a comment aside. A file removed or renamed
    narrows (its readers look it up by its path; a rename found by git's rename detection, whatever SCHEMAS names
    now). What cannot be compared (no PyYAML, no brain.schemadiff, a schema that does not parse) narrows too: the
    comparison errs towards a major version, as it errs towards a minor one before 1.0."""
    if not exists(repo, path, ref):
        return [f"removed or renamed since {tag}"]
    try:
        before = git(repo, "show", f"{tag}:{path}")
    except CannotTell:
        old = renamed_from(repo, tag, path, ref)
        return [f"renamed from {old} since {tag}"] if old else []   # else a file new to its format adds to it
    after = read(repo, path, ref)
    try:
        schemadiff = _engine(repo, "schemadiff")
    except ImportError as exc:
        return [f"cannot be compared, no brain.schemadiff ({exc}): the comparison errs towards a major version"]
    if schemadiff.is_schema(path):
        if not path.lower().endswith(".json") and not _yaml():
            return ["cannot be compared without PyYAML (pip install pyyaml): the comparison errs towards a major "
                    "version"]
        return list(schemadiff.compare(path, before, after).narrowed)
    old, new = _meant(before), _meant(after)
    gone = [line for line in old if line not in new]
    return [f"a template brain init writes, with {len(gone)} line(s) removed or changed (first: {gone[0].strip()!r}):"
            f" its meaning cannot be compared, the comparison errs towards a major version"] if gone else []


def _meant(text: str) -> list[str]:
    """A template's lines that mean something: neither blank nor a comment (YAML's and gitattributes' ``#``)."""
    return [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def renamed_from(repo: Path, tag: str, path: str, ref: str = "") -> str:
    """The path at ``tag`` that ``path`` was renamed from in the working tree (or the commit ``ref``), by git's rename
    detection over the whole tree; '' when it is not a rename. A schema whose SCHEMAS entry follows its rename is
    diffed under its new name only, as a file new to its format: this tells it apart."""
    try:
        out = git(repo, "diff", "-M", "--name-status", tag, *([ref] if ref else []))
    except CannotTell:
        return ""
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[0].startswith("R") and parts[2] == path:
            return parts[1]
    return ""


def breaking_schemas(repo: Path, tag: str, moved: list[str], ref: str = "") -> dict[str, list[str]]:
    """The schemas of ``moved`` (:func:`moved_schemas`) that narrow since ``tag``, each with what it narrows
    (:func:`narrowings`); the others only add, a minor's after 1.0."""
    found = {path: narrowings(repo, tag, path, ref) for path in moved}
    return {path: why for path, why in found.items() if why}


def coherence(repo: Path, tag: str, version: str) -> list[str]:
    """What the version PR left behind: every place that says the version, and that it moves forward."""
    problems = []
    now, before = TAG_RE.match(version), TAG_RE.match(tag)
    if not now:
        problems.append(f"the version {version!r} is not X.Y.Z")
    elif not before:
        problems.append(f"the last tag {tag!r} is not vX.Y.Z")
    elif tuple(map(int, now.groups())) <= tuple(map(int, before.groups())):
        problems.append(f"the version {version} is not after the last tag {tag}")
    pyproject = f"{BRAIN}/pyproject.toml"
    if f"research-graph @ git+https://github.com/RoJLD/brain.git@v{version}\"" not in read(repo, pyproject):
        problems.append(f"{pyproject} does not pin research-graph at v{version}")
    common = f"{SRC}/adapters/claude/hooks/common.sh"
    if not re.search(rf"^brain_version={re.escape(version)}\s*$", read(repo, common), re.M):
        problems.append(f"{common} does not say brain_version={version}")
    for path in ("CHANGELOG.md", f"{BRAIN}/CHANGELOG.md"):
        rest = heading(read(repo, path), version)
        if rest is None:
            problems.append(f"{path} has no section ## {version}")
        elif not DATE_RE.search(rest):
            problems.append(f"{path}: the section ## {version} has no date")
        elif path == f"{BRAIN}/CHANGELOG.md" and not theme(rest):
            problems.append(f"{path}: the section ## {version} names no theme: ## {version} — YYYY-MM-DD — what this "
                            f"release is about (docs/release.md, « The version policy »)")
    return problems


def policy(tag: str, version: str, changed: list[str], upgrade: str | None, grown: list[str] | None = None,
           breaking: dict[str, list[str]] | None = None) -> list[str]:
    """What a version may not hold (docs/release.md, « The version policy »). Before 1.0, a patch: a schema that
    moved (``changed``) or an Upgrade step beyond the standard ones; nothing for any other version. After 1.0
    (:func:`stable`, ROAD-5), a patch nor a minor: a schema that narrows (``breaking``, :func:`breaking_schemas`)
    or an Upgrade step beyond the standard ones, a major's; and a patch: a schema that only adds (``changed`` beside
    ``breaking``, or ``grown``: an optional key, a new format), a minor's."""
    if stable(tag):
        return _policy_after_one(tag, version, changed, upgrade, grown or [], breaking or {})
    if not is_patch(tag, version):
        return []
    problems = []
    rule = f"{version} is a patch of {tag}"
    if changed:
        problems.append(f"{rule} and registered schemas changed since {tag} ({', '.join(changed)}): a format that "
                        f"moves is a minor version, not a patch")
    beyond = steps_beyond_standard(upgrade or "")
    if beyond:
        problems.append(f"{rule} and its ### Upgrade asks more than the standard steps "
                        f"({', '.join(STANDARD_STEPS)}): {' | '.join(beyond)}; a change an owner must act on is a "
                        f"minor version, not a patch")
    return problems


def _policy_after_one(tag: str, version: str, changed: list[str], upgrade: str | None, grown: list[str],
                      breaking: dict[str, list[str]]) -> list[str]:
    """:func:`policy` from 1.0 on: an additive change is a minor, a change that breaks a brain is a major."""
    kind = bump(tag, version)
    if kind not in ("patch", "minor"):
        return []
    rule, problems = f"{version} is a {kind} of {tag}", []
    if breaking:
        what = "; ".join(f"{path}: {', '.join(why)}" for path, why in breaking.items())
        problems.append(f"{rule} and registered schemas narrowed since {tag} ({what}): a change that breaks a brain "
                        f"is a major version after 1.0 (docs/release.md, « After 1.0 »)")
    beyond = steps_beyond_standard(upgrade or "")
    if beyond:
        problems.append(f"{rule} and its ### Upgrade asks more than the standard steps ({', '.join(STANDARD_STEPS)}): "
                        f"{' | '.join(beyond)}; a change an owner must act on breaks a brain until they do, a major "
                        f"version after 1.0 (docs/release.md, « After 1.0 »)")
    added = [path for path in [*changed, *grown] if path not in breaking]
    if kind == "patch" and added:
        problems.append(f"{rule} and registered schemas grew since {tag} ({', '.join(added)}): an additive change (an "
                        f"optional key, a node type, a new format) is a minor version after 1.0, not a patch "
                        f"(docs/release.md, « After 1.0 »)")
    return problems


def sections(repo: Path, version: str, upgrade: str | None) -> list[str]:
    """What ``version``'s CHANGELOG sections miss, whatever the version: a standard step its ``### Upgrade`` does not
    number, an entry either section repeats from an earlier one."""
    changelog = f"{BRAIN}/CHANGELOG.md"
    problems = []
    missing = standard_steps_missing(upgrade or "")
    if missing:
        problems.append(f"{changelog}: the section ## {version} does not number the standard steps "
                        f"{', '.join(f'**{step}**' for step in missing)} in its ### Upgrade: every release asks them "
                        f"of an owner, each opening with its title in bold (docs/release.md, « The standard steps »)")
    for log in ("CHANGELOG.md", changelog):
        for entry, other in entries_already_released(read(repo, log), version):
            problems.append(f"{log}: the section ## {version} repeats an entry that {other} released: "
                            f"{entry[:100]}{'...' if len(entry) > 100 else ''}; take it out of ## Unreleased when "
                            f"release/X.Y merges back into main (docs/release.md, « 3. The tag »)")
    return problems


STORES = f"{BRAIN}/tests/fixtures/stores"


def old_store(repo: Path, tag: str) -> list[str]:
    """The fixture freeze of a version PR (docs/release.md, « The fixture freeze »; wi-brain-old-store-fixture): the
    brain the last tag's engine wrote, frozen under ``STORES/<tag>/``, so that the release's tests ran this checkout
    on the store an owner upgrades from. Nothing when it is there."""
    info = repo / STORES / tag / "freeze.json"
    try:
        frozen = json.loads(info.read_text(encoding="utf-8")).get("tag") == tag
    except (OSError, ValueError, AttributeError):
        frozen = False
    if frozen and (repo / STORES / tag / "brain" / "config.json").is_file():
        return []
    return [f"{STORES}/{tag}/: no store of {tag} frozen: the version PR freezes the brain the last tag wrote "
            f"(python {BRAIN}/installer/freeze_store.py {tag}; docs/release.md, « The fixture freeze »)"]


def wave_closure(repo: Path, store: Path, version: str, tag: str = "") -> list[str]:
    """The closure rule (docs/release.md, « 1. Before the version PR »): what the wave named by ``version`` in
    ``store`` still holds open, by brain.waves of this checkout, read with the last tag ``tag``.
    :class:`CannotTell` when it cannot be read."""
    return closure(repo, store, version, tag)[1]


def closure(repo: Path, store: Path, version: str, tag: str = "") -> tuple[str | None, list[str]]:
    """(the wave a version PR of ``version`` closes, as said: its id, its label and how when the release jumped or it
    shipped under another number, '' when none, None when the engine that read it names none; what
    :func:`wave_closure` refuses). The last tag ``tag`` tells what a wave reached without props.shipped_as shipped as
    (brain.waveclose.as_tagged), when the engine has it."""
    readable_store(store)
    try:
        import yaml   # before brain.graph, which exits on its own without it
        waves = _waves(repo)
    except ImportError as exc:
        raise CannotTell(f"--store needs PyYAML and this checkout's engine: {exc}") from exc
    try:
        plan = waves.load(store)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:   # research_graph.yamlio.load's errors
        raise CannotTell(f"--store {store}: cannot be read: {type(exc).__name__}: {exc}") from exc
    ship = _shipped(waves)
    plan = ship.as_tagged(plan, version, tag) if ship and tag else plan
    return (ship.closing(plan, version) if ship else None), waves.closure_problems(plan, version)


def _shipped(waves):
    """brain.waveclose beside the engine's brain.waves (:func:`_waves`), which says which wave a version PR ships
    (``closing``, ``as_tagged``); None for an installed engine older than this checkout, which has neither."""
    try:
        mod = importlib.import_module(f"{waves.__name__.rpartition('.')[0]}.waveclose")
    except (AttributeError, ImportError):
        return None
    return mod if hasattr(mod, "as_tagged") and hasattr(mod, "closing") else None


def closure_state(wave: str | None, found: list[str]) -> str:
    """What the line of the closure rule says of :func:`closure`'s result: the wave checked and whether it is closed,
    or that no wave has that release; an engine that names no wave (``wave`` None) is said so."""
    if wave is None:
        return ("open items left" if found else "closed or none") + " (this engine names no wave)"
    if not wave:
        return "no wave of that release, " + ("refused" if found else "none to close")
    return f"{wave}, " + ("refused" if found else "closed")


def _waves(repo: Path):
    """brain.waves, the installed engine's or this checkout's (:func:`_engine`)."""
    return _engine(repo, "waves")


def _read_by(repo: Path) -> str:
    """`` (read by brain X.Y.Z, <its folder>)``: which engine read the store, the installed one or this checkout's
    (:func:`_waves`), since a wave's label depends on it; '' when it cannot be told."""
    try:
        waves = _waves(repo)
        import brain
    except ImportError:
        return ""
    return f" (read by brain {getattr(brain, '__version__', '?')}, {Path(waves.__file__).resolve().parent})"


def readable_store(store: Path) -> None:
    """:class:`CannotTell` unless ``store`` is a graph store (its ``nodes/``)."""
    if not (store / "nodes").is_dir():
        raise CannotTell(f"--store {store}: not a graph store (no nodes/)")


def grown_lines(repo: Path, tag: str, grown: list[str], ref: str = "", after_one: bool = False) -> list[str]:
    """What check says of the schema files that did not move: a new format's files on their own line, then the
    schemas grown by optional keys only (both compatible with a patch; with ``after_one``, check's of a version the
    policy after 1.0 judges, a minor's). The preview after 1.0 names those schemas as reasons instead
    (:class:`Preview`, wi-brain-release-preview-after-1-0)."""
    added = {path for name in new_formats(repo, tag, ref) for path in registered(repo, ref)[name]}
    new, optional = [p for p in grown if p in added], [p for p in grown if p not in added]
    lines, fits = [], "a minor's after 1.0" if after_one else "compatible with a patch"
    if new:
        lines.append(f"new schemas since {tag}, a new format or the first schema of one, no reader changed "
                     f"({fits}): {', '.join(new)}")
    if optional:
        lines.append(f"registered schemas grown by optional keys only since {tag} ({fits}): "
                     f"{', '.join(optional)}")
    return lines


def after_one_lines(tag: str, version: str, changed: list[str], grown: list[str],
                    breaking: dict[str, list[str]]) -> list[str]:
    """What check says of a version judged by the policy after 1.0 (:func:`stable`): which number it moves, and the
    schemas that changed since ``tag`` split into those that only add (a minor's) and those that narrow (a
    major's)."""
    kind = bump(tag, version) or "version"
    added = [path for path in [*changed, *grown] if path not in breaking]
    lines = [f"a {kind} of {tag}, judged by the policy after 1.0: an additive change is a minor, a change that "
             f"breaks a brain a major"]
    if added:
        lines.append(f"registered schemas that only add since {tag} (a minor's): {', '.join(added)}")
    lines += [f"a registered schema that narrows since {tag} (a major's): {path}: {', '.join(why)}"
              for path, why in breaking.items()]
    return lines


def check(repo: Path, tag: str, store: Path | None = None) -> tuple[list[str], list[str]]:
    """(what it says, what fails) for the checkout ``repo`` against the tag ``tag``; ``store``: the graph store whose
    wave of this version must be closed."""
    versions = {name: version_in(repo, path) for name, path in VERSIONS.items()}
    for name, version in versions.items():
        if not version:
            return [], [f"{VERSIONS[name]}: no __version__ ({name})"]
    import changelog as frag   # beside this file (sys.path above): wi-brain-changelog-unreleased-collisions
    # every PR: a malformed fragment, a '## Unreleased' section again, a standard step copied by a second fragment, a
    # line repeating a records ADR (notes: what that check could not read, no records store being reachable)
    notes: list[str] = []
    fragments = frag.check(repo, notes) + standard_step_copies(repo, frag.load(repo, "brain")[0])
    if all(version == tag.removeprefix("v") for version in versions.values()):
        return [f"not a version PR: both distributions are at {tag}; the changelog fragments checked", *notes], \
            fragments
    if len(set(versions.values())) > 1:
        return [], [f"the versions differ: {versions}; a tag is both distributions at one version"]
    version = versions["brain"]
    said = [f"version PR: {tag} -> {version}", *notes]
    problems = fragments + coherence(repo, tag, version)
    problems += [f"{p}: a fragment not compiled into ## {version} (python {BRAIN}/installer/changelog.py compile "
                 f"{version} --theme T --write)" for p in frag.pending(repo)]
    changed, grown = moved_schemas(repo, tag, changed_schemas(repo, tag))
    said += grown_lines(repo, tag, grown, after_one=stable(tag))
    changelog = f"{BRAIN}/CHANGELOG.md"
    upgrade = upgrade_section(read(repo, changelog), version)
    if not changed:
        said.append(f"no registered schema changed since {tag}")
    else:
        said.append(f"registered schemas changed since {tag}: {', '.join(changed)}")
        if not upgrade:
            problems.append(f"{changelog}: registered schemas changed since {tag} ({', '.join(changed)}) and the "
                            f"section ## {version} has no ### Upgrade with something in it: number the standard "
                            f"steps and what an owner does beyond them (docs/release.md, « The standard steps »)")
    problems += sections(repo, version, upgrade)
    problems += old_store(repo, tag)
    breaking = breaking_schemas(repo, tag, changed) if stable(tag) else {}
    if stable(tag):
        said += after_one_lines(tag, version, changed, grown, breaking)
    elif is_patch(tag, version):
        said.append(f"a patch of {tag}: it may hold no schema that moves and no Upgrade step beyond the standard ones")
    problems += policy(tag, version, changed, upgrade, grown, breaking)
    if store is not None:
        wave, found = closure(repo, store, version, tag)
        said.append(f"the wave {version} in {store}{_read_by(repo)}: " + closure_state(wave, found))
        problems += found
    return said, problems


def _rel(repo: Path, path: Path) -> str:
    try:
        return path.relative_to(repo).as_posix()
    except ValueError:
        return path.as_posix()


def _step_title(line: str) -> str:
    """The compared title of a step line, numbered or not; '' without a bold title."""
    step = STEP_RE.match(line.strip())
    title = TITLE_RE.match(step.group(1) if step else line.strip())
    return _title(title.group(1)) if title else ""


def fragment_steps(body: str) -> list[str]:
    """The steps an Upgrade fragment asks, as their lines: its numbered lines (:data:`STEP_RE`, as the version PR's
    ``### Upgrade`` is read), else the first line of each paragraph that opens with a bold title (a step the version PR
    will number, as ``packages/brain/changes/README.md`` asks); a paragraph without one is no step (an introduction, or
    a closing paragraph such as « Nothing to run for the rest »)."""
    lines = body.splitlines()
    numbered = [line.strip() for line in lines if STEP_RE.match(line)]
    if numbered:
        return numbered
    return [line.strip() for k, line in enumerate(lines)
            if TITLE_RE.match(line) and (k == 0 or not lines[k - 1].strip())]


def standard_step_copies(repo: Path, fragments: list) -> list[str]:
    """Each standard step that the pending Upgrade fragments ask more than once (two fragments, or one twice): the
    compiled ``### Upgrade`` would list it twice (les-brain-upgrade-fragment-copies-standard, wi-brain-release-preview).
    A PR adds its own step, never a copy of the standard ones, which one fragment holds for the whole release."""
    standard = {_title(step): step for step in STANDARD_STEPS}
    holders: dict[str, list[str]] = {}
    for f in fragments:
        if f.section == "Upgrade":
            for line in fragment_steps(f.body):
                if _step_title(line) in standard:
                    holders.setdefault(_step_title(line), []).append(_rel(repo, f.path))
    return [f"the standard step **{standard[title]}** is asked {len(paths)} times by the Upgrade fragments "
            f"({', '.join(paths)}): one fragment holds the standard steps for the whole release; a PR's fragment "
            f"adds only its own step (docs/release.md, « The release preview »)"
            for title, paths in holders.items() if len(paths) > 1]


def next_patch(tag: str) -> str:
    """X.Y.Z+1 of the tag ``vX.Y.Z``, '' when it is not one."""
    match = TAG_RE.match(tag)
    return f"{match.group(1)}.{match.group(2)}.{int(match.group(3)) + 1}" if match else ""


def next_minor(tag: str) -> str:
    match = TAG_RE.match(tag)
    return f"{match.group(1)}.{int(match.group(2)) + 1}.0" if match else ""


def next_major(tag: str) -> str:
    """X+1.0.0 of the tag ``vX.Y.Z``, '' when it is not one."""
    match = TAG_RE.match(tag)
    return f"{int(match.group(1)) + 1}.0.0" if match else ""


def pr_files(repo: Path, base: str) -> set[str]:
    """The files this branch changes since it left ``base``: committed, staged, unstaged and untracked ones (the
    preview can run before a commit)."""
    fork = git(repo, "merge-base", base, "HEAD")
    files = set(git(repo, "diff", "--name-only", fork).splitlines())
    files |= set(git(repo, "ls-files", "--others", "--exclude-standard").splitlines())
    return {f for f in files if f}


NEXT = {"patch": next_patch, "minor": next_minor, "major": next_major}


class Preview:
    """What the next release would be if it were cut now as a patch of ``tag`` (:func:`preview`).

    Before 1.0 (the policy before 1.0) a patch or a minor: ``moved`` are the registered schemas whose format moved,
    ``grown`` the lines of those that grew within a patch. From a tag 1.0.0 on (:func:`stable`, « After 1.0 ») a patch,
    a minor or a major: ``moved`` are every registered schema changed since the tag, ``breaking`` those of them that
    narrow (each with what it narrows: a major's), the others only add (a minor's), and an Upgrade step beyond the
    standard ones is a major's (wi-brain-release-preview-after-1-0)."""

    def __init__(self, tag: str, moved: list[str], grown: list[str], beyond: list[tuple[str, str]],
                 copies: list[str], touched: set[str] | None, version_pr: bool, ref: str = "", sha: str = "",
                 firsts: dict[str, dict] | None = None, breaking: dict[str, list[str]] | None = None):
        self.tag, self.moved, self.grown, self.beyond, self.copies = tag, moved, grown, beyond, copies
        self.touched, self.version_pr = touched, version_pr
        # --ref: the commit previewed instead of the working tree; firsts: each reason's path -> the first commit
        # since the tag that made it a reason ({sha, subject, pr, order}: :func:`firsts`)
        self.ref, self.sha, self.firsts = ref, sha, firsts or {}
        self.after_one, self.breaking = stable(tag), breaking or {}

    @property
    def kind(self) -> str:
        """``patch``, ``minor`` or (from a tag 1.0.0 on) ``major``."""
        if self.after_one and (self.breaking or self.beyond):
            return "major"
        return "minor" if self.moved or self.beyond else "patch"

    @property
    def minor(self) -> bool:
        """Whether the next release is more than a patch (a minor, or after 1.0 a major)."""
        return self.kind != "patch"

    def release(self) -> str:
        return NEXT[self.kind](self.tag)

    def reasons(self) -> tuple[list[str], list[tuple[str, str]]]:
        """(the schemas, the Upgrade steps) that make the release the kind it is: a major's (the schemas that
        narrow, the steps) for a major, every moved schema and step for a minor, none for a patch."""
        if self.kind == "major":
            return [p for p in self.moved if p in self.breaking], self.beyond
        if self.kind == "minor":
            return self.moved, self.beyond
        return [], []

    def tipped_by(self) -> dict | None:
        """The first commit since the tag that brought a reason for the kind it is: the PR that tipped it (None for
        a patch, or while no reason is committed yet)."""
        schemas, steps = self.reasons()
        paths = set(schemas) | {path for path, _ in steps}
        found = [self.firsts[p] for p in paths if p in self.firsts]
        return min(found, key=lambda f: f["order"]) if found else None

    def mine(self) -> list[str]:
        """The reasons for the kind it is that this branch's own files carry ([] without ``--base``)."""
        if self.touched is None:
            return []
        schemas, steps = self.reasons()
        return ([p for p in schemas if p in self.touched]
                + [f"{path}: {line}" for path, line in steps if path in self.touched])

    def verdict(self) -> str:
        patch, minor, kind = next_patch(self.tag), next_minor(self.tag), self.kind
        if kind == "patch":
            if self.after_one:
                return (f"a patch, {patch}: nothing pending changes a registered schema or asks an Upgrade step "
                        f"beyond the standard ones")
            return f"a patch, {patch}: nothing pending moves a format or asks an Upgrade step beyond the standard ones"
        said = (f"a major, {self.release()}, not the patch {patch} nor the minor {minor}" if kind == "major"
                else f"a minor, {minor}, not the patch {patch}")
        if self.touched is None:
            return said
        schemas, steps = self.reasons()
        mine, total = len(self.mine()), len(schemas) + len(steps)
        if not mine:
            return f"{said}, already before this PR, which adds no reason"
        if mine == total:
            return f"{said}, because of this PR"
        return f"{said}; this PR carries {mine} of its {total} reasons"

    def lines(self) -> list[str]:
        out = [f"the next release after {self.tag}: {self.verdict()}"]
        if self.after_one:
            out.append("judged by the policy after 1.0: an additive change is a minor, a change that breaks a brain "
                       "a major")
        if self.version_pr:
            out.append("a version PR: release-check judges it, this preview reads only the pending fragments")
        mine = set(self.mine())

        def ours(reason: str) -> str:
            return f"{reason} (this PR)" if reason in mine else reason

        if self.after_one:
            out += [f"a registered schema that narrows since {self.tag} (a major's): {ours(p)}: "
                    f"{', '.join(self.breaking[p])}" if p in self.breaking
                    else f"a registered schema that only adds since {self.tag} (a minor's): {ours(p)}"
                    for p in self.moved] or [f"no registered schema changed since {self.tag}"]
        else:
            out += [f"a registered schema moved since {self.tag}: {ours(p)}" for p in self.moved] or \
                   [f"no registered schema moved since {self.tag}"]
        out += self.grown
        major = " (a major's)" if self.after_one else ""
        out += [f"an Upgrade step beyond the standard ones{major}: {ours(f'{path}: {line}')}"
                for path, line in self.beyond] or ["no pending Upgrade step beyond the standard ones"]
        out += [f"a fragment copies a standard step: {c}" for c in self.copies]
        first = self.tipped_by()
        if first:
            out.append(f"first tipped to a {self.kind} by {first['sha']} {first['subject']}")
        return out

    def as_dict(self) -> dict:
        """The preview as data (``--json``; brain wave check and brain next read it, wi-brain-wave-version-forecast):
        ``release`` is the version the next release would be, ``kind`` patch or minor (from a tag 1.0.0 on patch,
        minor or major, with the key ``major`` and each schema's ``narrows``), each reason with the first commit that
        brought it. Before 1.0 its keys are those of the preview before wi-brain-release-preview-after-1-0."""
        def public(got: dict | None) -> dict | None:
            return {k: v for k, v in got.items() if k != "order"} if got else None

        def schema(p: str) -> dict:
            said = {"kind": "schema", "path": p, "first": public(self.firsts.get(p))}
            return said | ({"narrows": list(self.breaking.get(p, []))} if self.after_one else {})

        data = {"tag": self.tag, "ref": self.ref, "sha": self.sha, "kind": self.kind, "release": self.release(),
                "patch": next_patch(self.tag), "minor": next_minor(self.tag)}
        if self.after_one:
            data["major"] = next_major(self.tag)
        return data | {"verdict": self.verdict(), "version_pr": self.version_pr,
                       "reasons": [schema(p) for p in self.moved]
                       + [{"kind": "upgrade", "path": path, "step": line, "first": public(self.firsts.get(path))}
                          for path, line in self.beyond],
                       "tipped_by": public(self.tipped_by()), "lines": self.lines()}

    def markdown(self) -> str:
        head = self.kind.capitalize()
        rest = self.lines()
        body = "\n".join(f"- {line}" for line in rest[1:])
        if self.after_one:
            policy = ("docs/release.md, « After 1.0 »; the number is the owner's decision at the version PR, where "
                      "release-check refuses a patch or a minor that holds a major's reason")
        else:
            policy = ("docs/release.md, « The version policy »; a minor version is the owner's decision at the "
                      "version PR")
        return (f"### Release preview: {head}\n\n{rest[0][0].upper()}{rest[0][1:]}.\n\n{body}\n\n"
                f"Advisory: the policy is {policy}.\n")


PR_RE = re.compile(r"^Merge pull request #(\d+)\b")


def firsts(repo: Path, tag: str, ref: str, paths: set[str], made: dict | None = None) -> dict[str, dict]:
    """Each of ``paths`` -> the first commit of ``tag..ref`` (HEAD without ``ref``) on the first-parent line that
    made it a reason: {sha, subject, pr (the merged PR's number, or None), order}. ``made``: path -> a test of a
    commit's sha (is the path a reason at that commit?); a path without one counts from the first commit that
    touched it. A path no commit made a reason yet (an uncommitted fragment) is left out. A merge commit counts by
    its diff with its first parent."""
    if not paths:
        return {}
    made = made or {}
    log = git(repo, "log", "--first-parent", "--diff-merges=first-parent", "--reverse", "--name-only",
              "--format=%x00%h%x09%s", f"{tag}..{ref or 'HEAD'}", "--", *sorted(paths))
    found: dict[str, dict] = {}
    for order, block in enumerate(log.split("\x00")[1:]):
        head, _, names = block.partition("\n")
        sha, _, subject = head.partition("\t")
        pr = PR_RE.match(subject)
        for name in names.splitlines():
            name = name.strip()
            if name in paths and name not in found and (name not in made or made[name](sha)):
                found[name] = {"sha": sha, "subject": subject, "pr": int(pr.group(1)) if pr else None,
                               "order": order}
    return found


def fragments_at(repo: Path, ref: str = "") -> list:
    """The brain's changelog fragments: the working tree's, or the commit ``ref``'s (read with git, the working tree
    left alone); a malformed one is left out, as changelog.load does."""
    import changelog as frag
    if not ref:
        return frag.load(repo, "brain")[0]
    folder = frag.DISTRIBUTIONS["brain"][0]
    names = git(repo, "ls-tree", "--name-only", f"{ref}:{folder}").splitlines() if exists(repo, folder, ref) else []
    out = []
    for name in sorted(n for n in names if n.endswith(".md") and n.lower() != "readme.md"):
        got, _ = frag.parse_text(repo / folder / name, read(repo, f"{folder}/{name}", ref))
        if got:
            out.append(got)
    return out


def preview(repo: Path, tag: str, base: str = "", ref: str = "") -> Preview:
    """The release preview (wi-brain-release-preview; the owner's decision of 2026-11-10, point 3): the version policy
    of :func:`policy` applied now, as if the next release were a patch of ``tag``, to the registered schemas that
    moved since it (:func:`moved_schemas`) and to the pending Upgrade fragments' steps beyond the standard ones
    (:func:`fragment_steps`), with the fragments that copy a standard step; ``base`` (the PR's target branch) names
    which reasons this branch's own files carry; ``ref`` (a commit, such as origin/main) is previewed instead of the
    working tree, read with git, the checkout left as it is (brain wave check and brain next,
    wi-brain-wave-version-forecast).

    From a tag 1.0.0 on (:func:`stable`) it judges by « After 1.0 », as :func:`policy` judges a version PR: every
    registered schema changed since the tag is a reason for a minor, one that narrows (:func:`breaking_schemas`, the
    schemas that moved, as release-check compares them) and an Upgrade step beyond the standard ones a reason for a
    major; a narrowing counts from the first commit that narrowed it (wi-brain-release-preview-after-1-0)."""
    fragments = fragments_at(repo, ref)
    moved, grown, breaking = _schema_reasons(repo, tag, ref)
    standard = {_title(step) for step in STANDARD_STEPS}
    beyond = [(_rel(repo, f.path), line) for f in fragments if f.section == "Upgrade"
              for line in fragment_steps(f.body) if _step_title(line) not in standard]
    version = version_in(repo, VERSIONS["brain"], ref)
    version_pr = {version_in(repo, path, ref) for path in VERSIONS.values()} != {tag.removeprefix("v")}
    if version_pr:   # the fragments are compiled: the version's ### Upgrade holds its steps
        log = f"{BRAIN}/CHANGELOG.md"
        beyond += [(log, line) for line in steps_beyond_standard(upgrade_section(read(repo, log, ref), version) or "")]
    reasons, made = set(moved), _schema_made(repo, tag, moved, breaking)
    for path in {path for path, _ in beyond} - {f"{BRAIN}/CHANGELOG.md"}:   # a version PR's CHANGELOG: no first
        reasons.add(path)
        made[path] = lambda sha, path=path: _beyond_at(repo, path, sha, standard)
    return Preview(tag, moved, grown_lines(repo, tag, grown, ref), beyond, standard_step_copies(repo, fragments),
                   pr_files(repo, base) if base else None, version_pr, ref,
                   git(repo, "rev-parse", "--short", ref or "HEAD"), firsts(repo, tag, ref, reasons, made), breaking)


def _schema_reasons(repo: Path, tag: str, ref: str = "") -> tuple[list[str], list[str], dict[str, list[str]]]:
    """(moved, grown, breaking) for :class:`Preview`: before 1.0 :func:`moved_schemas`'s split and no breaking; from
    a tag 1.0.0 on every changed schema is a reason (a schema that only grew is a minor's, said on its own line, not
    a grown one), and those that narrow (:func:`breaking_schemas`, over the schemas that moved, as release-check
    compares them) a major's."""
    moved, grown = moved_schemas(repo, tag, changed_schemas(repo, tag, ref), ref)
    if not stable(tag):
        return moved, grown, {}
    return moved + grown, [], breaking_schemas(repo, tag, moved, ref)


def _schema_made(repo: Path, tag: str, moved: list[str], breaking: dict[str, list[str]]) -> dict:
    """path -> the test of a commit that made that schema a reason (:func:`firsts`): from a tag 1.0.0 on, a narrowing
    counts from the commit it narrowed at (an addition from its first commit); before 1.0, a schema that may grow
    within a patch counts from the commit it moved at."""
    if stable(tag):
        return {path: (lambda sha, path=path: bool(narrowings(repo, tag, path, sha))) for path in breaking}
    return {path: (lambda sha, path=path: _moved_at(repo, tag, path, sha)) for path in set(moved) & growing()}


def _moved_at(repo: Path, tag: str, path: str, sha: str) -> bool:
    """Whether the schema ``path`` at the commit ``sha`` moved from ``tag``'s (gone, unreadable or not additive)."""
    try:
        old, new = git(repo, "show", f"{tag}:{path}"), git(repo, "show", f"{sha}:{path}")
        return not additive(json.loads(old), json.loads(new))
    except (CannotTell, ValueError):
        return True


def _beyond_at(repo: Path, path: str, sha: str, standard: set[str]) -> bool:
    """Whether the Upgrade fragment ``path`` at the commit ``sha`` asks a step beyond the standard ones."""
    import changelog as frag
    got, _ = frag.parse_text(repo / path, read(repo, path, sha))
    return bool(got and got.section == "Upgrade"
                and any(_step_title(line) not in standard for line in fragment_steps(got.body)))


def run_preview(repo: Path, tag: str, base: str, summary: str, ref: str = "", as_json: bool = False) -> int:
    """Print the preview (``as_json``: as data, nothing appended), append it to ``summary`` (the job's
    $GITHUB_STEP_SUMMARY); exit 0 whatever it says (the job is advisory), 2 when it cannot tell."""
    try:
        said = preview(repo, tag or last_tag(repo, ref), base, ref)
    except (CannotTell, OSError, UnicodeDecodeError) as exc:   # a fragment that is not UTF-8 included
        print(f"release-preview: cannot tell: {exc}", file=sys.stderr)
        return 2
    if as_json:
        print(json.dumps(said.as_dict(), indent=2, ensure_ascii=False))
        return 0
    for line in said.lines():
        print(f"release-preview: {line}")
    if summary:
        try:
            with open(summary, "a", encoding="utf-8") as out:
                out.write(said.markdown())
        except OSError as exc:
            print(f"release-preview: the summary not written: {exc}", file=sys.stderr)
    return 0


def ref_problem(ref: str, base: str) -> str:
    """Why ``--ref`` cannot be previewed as given ('' when it can): a value git would read as an option, or ``--base``
    beside it (--base names this branch's files in the working tree, --ref a commit)."""
    if ref.startswith("-"):
        return f"--ref {ref!r} is no commit"
    if ref and base:
        return "--base names this branch's own files in the working tree, --ref a commit: one or the other"
    return ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The version PR's check (docs/release.md).")
    ap.add_argument("--repo", default=".", help="the checkout (default: here)")
    ap.add_argument("--against", default="", help="the tag to compare with (default: the last tag before HEAD)")
    ap.add_argument("--store", default="", help="the graph store that plans the releases: its wave of this version "
                                                "must be closed (brain wave close)")
    ap.add_argument("--preview", action="store_true",
                    help="the release preview, on any PR: would the next release be a patch of the last tag? Prints "
                         "the schemas that moved (from a tag 1.0.0 on: that changed, each a minor's or, when it "
                         "narrows, a major's), the pending Upgrade steps beyond the standard ones and the fragments "
                         "that copy one; exit 0 whatever it says (docs/release.md, « The release preview »)")
    ap.add_argument("--base", default="", help="with --preview: the PR's target (origin/main), to say which reasons "
                                               "this branch carries")
    ap.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY", ""),
                    help="with --preview: a Markdown file the preview is appended to (default: $GITHUB_STEP_SUMMARY)")
    ap.add_argument("--ref", default="", help="with --preview: preview this commit (origin/main) instead of the "
                                              "working tree, read with git; the checkout is left as it is")
    ap.add_argument("--json", action="store_true", help="with --preview: the preview as data on stdout, no summary "
                                                        "written (brain wave check and brain next read it)")
    args = ap.parse_args(argv)
    # Its messages quote docs/release.md's « » titles: a pipe on Windows is in the ANSI code page, and a reader of
    # UTF-8 (CI, a test) would fail on them. A console is written in UTF-16 whatever this says.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    repo = Path(args.repo)
    if args.preview and ref_problem(args.ref, args.base):
        print(f"release-preview: cannot tell: {ref_problem(args.ref, args.base)}", file=sys.stderr)
        return 2
    if args.preview:
        return run_preview(repo, args.against, args.base, "" if args.json else args.summary, args.ref, args.json)
    try:
        if args.store:   # on any PR: a --store that is no store is said, not skipped with the rest
            readable_store(Path(args.store))
        said, problems = check(repo, args.against or last_tag(repo), Path(args.store) if args.store else None)
    except CannotTell as exc:
        print(f"release-check: cannot tell: {exc}", file=sys.stderr)
        return 2
    for line in said:
        print(f"release-check: {line}")
    for line in problems:
        print(f"release-check: FAILED: {line}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
