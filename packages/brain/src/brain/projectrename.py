"""``brain project rename OLD NEW``: a project given another registry key, the plan, then ``--apply``.
Its old key goes to the entry's ``aliases`` (brain.projectids): ``--project OLD``, a scope reference and an old record
still resolve to it with a notice, no other project may ever take it, and a private project's old name stays denied. A
key taken back (A to B, then B to A) leaves the aliases.

What it rewrites, all in the brain's own checkout, for one PR:

- ``projects.yaml``: the entry's key and its aliases; the other entries' ``parent``, ``backlog.in`` and lineage targets;
- ``scopes.yaml``'s ``parent`` and ``permissions.yaml``'s ``project`` and ``projects``;
- the graph's generated ids that carry the key (``project-<key>``, ``cfg:<key>:...``) in every store of the checkout,
  so that the hand edges to them hold (brain.noderename).

What it names and leaves: the other settings that hold the key as a value (``config.json``, ``members.yaml``: read by
people first), the folders and repos that bear the name (paths are addresses, not ids), and the files this machine keeps
under the old key in BRAIN_HOME. The append-only ledgers keep it, and their readers ask :func:`brain.projectids.names`.

The new text of each file is read back and compared with what the rename should give, and the registry as it would be is
checked as brain check does, before anything is written.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import (claims, classes, config, crossstore, graph, noderename, notes, paths, permissions, project_add,
               projectids, projectnodes, scopes, settingnodes)

#: The keys whose value names a project, by file; in the registry ``in`` may carry a store (``<project>:<store>``).
REGISTRY_KEYS = ("parent", "in", *(k for k in projectids.LINEAGE_KINDS if k != "became"))
FILE_KEYS = {"scopes.yaml": ("parent",), permissions.FILE: ("project", "projects")}
NAMED = (config.FILE, "members.yaml")   # where a value that names the project is listed, for a person to change


class RenameError(project_add.AddError):
    """A rename that cannot be done as asked: nothing is written (exit 2)."""


@dataclass
class Plan:
    old: str
    new: str
    registry: Path
    texts: dict[Path, tuple[str, str]] = field(default_factory=dict)   # file -> (its new text, its line ending)
    counts: dict[str, int] = field(default_factory=dict)
    by_hand: list[str] = field(default_factory=list)      # settings that name the old key, left to a person
    elsewhere: list[str] = field(default_factory=list)    # another checkout's stores whose edges name it
    kept: list[str] = field(default_factory=list)         # this machine's files under the old key


def _renamed(value, old: str, new: str):
    """A reference's value: the key itself, the project of a ``<project>:<store>``, or a list of them."""
    if isinstance(value, list):
        return [_renamed(v, old, new) for v in value]
    if isinstance(value, str) and (value == old or value.startswith(f"{old}:")):
        return new + value[len(old):]
    return value


def _refs_after(data, keys: tuple[str, ...], old: str, new: str):
    """``data`` with the value of each of ``keys``, at any depth, naming ``new`` where it named ``old``."""
    if isinstance(data, dict):
        return {k: _renamed(v, old, new) if k in keys else _refs_after(v, keys, old, new) for k, v in data.items()}
    if isinstance(data, list):
        return [_refs_after(v, keys, old, new) for v in data]
    return data


def _refs_text(text: str, keys: tuple[str, ...], old: str, new: str) -> str:
    """The same on the text: a scalar, or a flow list on one line."""
    key = rf"((?:^[ \t]*(?:-[ \t]+)?|[{{,][ \t]*)(?:{'|'.join(keys)})[ \t]*:[ \t]*)"
    name = re.compile(rf"(?<![\w.:/-]){re.escape(old)}(?![\w./-])")
    return re.sub(key + r"(\[[^\]\n]*\]|\"[^\"\n]*\"|'[^'\n]*'|[^\s,}#]+)",
                  lambda m: m.group(1) + name.sub(new, m.group(2)), text, flags=re.M)


def _entry_after(entry, old: str, new: str):
    kept = [a for a in projectids.aliases(entry) if a != new] + [old]
    return {"aliases": kept, **{k: v for k, v in (entry or {}).items() if k != "aliases"}}


def _entry_text(text: str, names: list[str], old: str, new: str) -> str:
    """The registry's text with the entry's key renamed and its aliases written, on a line of their own under the key
    (a block entry), or first in its flow mapping. An ``aliases`` of one line is replaced; another shape is refused by
    the comparison."""
    m = re.search(rf"^([\"']?){re.escape(old)}\1[ \t]*:", text, re.M)
    if m is None:
        raise RenameError(f"{old}: its entry is not at a line's start: rename it by hand")
    after = re.search(r"^[^\s#]", text[m.end():], re.M)
    end = m.end() + after.start() if after else len(text)
    body = text[m.end():end]
    line = f"aliases: [{', '.join(names)}]"
    held = re.search(r"((?:^[ \t]+|[{,][ \t]*))aliases[ \t]*:[ \t]*\[[^\]\n]*\]", body, re.M)
    if held:
        body = body[:held.start()] + held.group(1) + line + body[held.end():]
    elif flow := re.match(r"[ \t]*\{", body):
        rest = body[flow.end():]
        body = flow.group() + line + ("" if rest.lstrip().startswith("}") else ", ") + rest
    else:
        first, nl, rest = body.partition("\n")
        indent = re.search(r"^([ \t]+)[^\s#]", rest, re.M)
        body = f"{first}{nl or chr(10)}{indent.group(1) if indent else '  '}{line}\n{rest}"
    return text[:m.start()] + new + ":" + body + text[end:]


def _file(p: Plan, path: Path, text: str, nl: str, want) -> None:
    if graph.load_yaml(text) != want:
        raise RenameError(f"{path}: it cannot be rewritten to name {p.new} and change nothing else: by hand, then")
    p.texts[path] = (text, nl)


def _registry(p: Plan) -> None:
    text, nl = notes.read(p.registry)
    data = graph.load_yaml(text)
    after = {p.new if k == p.old else k: _entry_after(e, p.old, p.new) if k == p.old else e for k, e in data.items()}
    want = _refs_after(after, REGISTRY_KEYS, p.old, p.new)
    text = _entry_text(text, want[p.new]["aliases"], p.old, p.new)
    _file(p, p.registry, _refs_text(text, REGISTRY_KEYS, p.old, p.new), nl, want)


def _others(p: Plan, cfg: config.Config) -> None:
    """The brain's other YAML files that name the project by a key read as one (:data:`FILE_KEYS`)."""
    for f in (scopes.scopes_file(cfg), permissions.permissions_file(cfg.root)):
        if f is None or f.name not in FILE_KEYS or f.resolve().parent != p.registry.resolve().parent:
            continue
        text, nl = notes.read(f)
        data = graph.load_yaml(text)
        want = _refs_after(data, FILE_KEYS[f.name], p.old, p.new)
        if want != data:
            _file(p, f, _refs_text(text, FILE_KEYS[f.name], p.old, p.new), nl, want)


def _places(data, old: str, at: str = "") -> list[str]:
    """Where ``data`` holds ``old`` as a key or a whole value: ``a.b``, ``a[]``."""
    if isinstance(data, dict):
        return [x for k, v in data.items() for x in ([f"{at}.{k}".lstrip(".")] if k == old else [])
                + _places(v, old, f"{at}.{k}".lstrip("."))]
    if isinstance(data, list):
        return [x for v in data for x in _places(v, old, f"{at}[]")]
    return [at] if data == old else []


def _stores(p: Plan, root: Path) -> None:
    """The generated ids that carry the key, in the stores of this checkout."""
    held = [s for _, s in crossstore._registry(root) if noderename._checkout(s) == noderename._checkout(root)]
    if not held:
        return
    prefix = f"{settingnodes.PREFIX}{p.old}:"
    ids = {str(e.get(k)) for s in held for e in crossstore.edges(s) for k in ("from", "to")}
    ids |= {nid for s in held for nid in graph.node_index(s) if nid.startswith(prefix)}
    names = {i: f"{settingnodes.PREFIX}{p.new}:{i[len(prefix):]}" for i in ids if i.startswith(prefix)}
    names[projectnodes.node_id(p.old)] = projectnodes.node_id(p.new)
    found = noderename.references(root, held[0], names)
    p.texts |= found.texts
    p.counts |= found.counts
    p.elsewhere = found.elsewhere


def _home_files(old: str) -> list[str]:
    """What this machine keeps under the key: the files and folders of BRAIN_HOME named after it, two levels down
    (brain.classes' gated walk: a secret store is never entered)."""
    home = paths.brain_home()
    rels = {f.relative_to(home).parts[:2] for _, f in classes.home_files()}
    return sorted({"/".join(parts[:i + 1]) for parts in rels for i, part in enumerate(parts)
                   if old in (part, Path(part).stem)})


def _check_names(p: Plan, cfg: config.Config) -> None:
    data = project_add._raw(p.registry)
    held = projectids.alias_map(data, scopes.nodes_of(cfg)).get(p.old)
    if p.old not in data:
        raise RenameError(f"{p.old}: no project of {p.registry}" + (f" (an alias of {held}: rename {held})" if held
                                                                     else ""))
    if p.new == p.old:
        raise RenameError(f"{p.new}: its key already")
    if not projectids.ID.match(p.new) or p.new == scopes.GLOBAL:
        raise RenameError(f"{p.new!r}: a project's key is kebab-case from a letter (a-z, 0-9, -), 2 to 40 characters")
    if p.new not in projectids.aliases(data[p.old]):   # a name it had may be taken back
        taken = projectids.taken(data, scopes.nodes_of(cfg)).get(p.new)
        if taken:
            raise RenameError(f"{p.new} is {taken} already: an id or an alias is never reused")
    if any(isinstance(r, dict) and r.get("project") == p.old for r in claims.held().values()):
        raise RenameError(f"{p.old}: this machine holds claims of its items, kept by its key: release them first "
                          "(brain claims)")


def _checked(p: Plan, cfg: config.Config) -> None:
    """RenameError when the registry as it would be adds an error to brain check's."""
    def plain(errors) -> set[str]:   # an error already there names the project by its new key: the same error
        return {re.sub(rf"(?<![\w-]){re.escape(p.new)}(?![\w-])", p.old, e) for e in errors}
    before = plain(project_add._errors(p.registry, cfg)[0])
    tree = scopes.scopes_file(cfg)
    tmps = {f: f.with_name(f".{f.name}.{os.getpid()}.rename") for f in (p.registry, tree) if f in p.texts}
    try:
        for f, tmp in tmps.items():
            notes.write(tmp, *p.texts[f])
        with project_add._env(**({scopes.ENV: str(tmps[tree])} if tree in tmps else {})):
            after = project_add._errors(tmps[p.registry], cfg)[0]
    finally:
        for tmp in tmps.values():
            tmp.unlink(missing_ok=True)
    for f, tmp in tmps.items():
        after = {e.replace(str(tmp), str(f)).replace(tmp.name, f.name) for e in after}
    new = sorted(plain(after) - before)
    if new:
        raise RenameError("the rename would add to brain check: " + "; ".join(new[:3]))


def plan(registry: Path, old: str, new: str) -> Plan:
    """What renaming the project ``old`` to ``new`` rewrites and leaves, the brain at ``registry`` being the one acted
    on (brain.project_add.this_brain around the call); RenameError when it may not be."""
    cfg = config.load(registry.parent)
    p = Plan(old, new, registry)
    _check_names(p, cfg)
    _registry(p)
    _others(p, cfg)
    _checked(p, cfg)
    _stores(p, registry.parent)
    for name in NAMED:
        f = registry.parent / name
        if f.is_file():
            data = json.loads(f.read_text(encoding="utf-8")) if f.suffix == ".json" else graph.load_yaml_file(f)
            p.by_hand += [f"{name}: {at}" for at in dict.fromkeys(_places(data, old))]
    p.kept = _home_files(old)
    return p


def render(p: Plan, applied: bool) -> list[str]:
    top = p.registry.parent
    out = [f"rename: project {p.old} -> {p.new}; {p.old} stays its alias: it still resolves and no other project may "
           "take it"]
    out += [f"  {f.relative_to(top).as_posix()}" for f in p.texts if f.parent == top]
    out += [f"  {name}: {n} entr{'y' if n == 1 else 'ies'}" for name, n in p.counts.items()]
    out += [f"  to change by hand, in the same PR if it means the project: {x}" for x in p.by_hand]
    out += [f"  to write there, by its own PR: {x} still name(s) the project's old node" for x in p.elsewhere]
    if p.kept:
        out.append(f"  kept under the old key on this machine (a view is rebuilt under the new one, a history stays "
                   f"where it is): {', '.join(p.kept)}")
    out.append("  its folders, its repos and its scheduled tasks keep their names: they are addresses, not ids")
    out.append("written; then brain sync and brain check (a PR of this brain)" if applied
               else "plan only: --apply writes it")
    return out


def main(args) -> int:
    t0 = time.monotonic()
    try:
        registry = project_add.registry_of(getattr(args, "root", None))
        with project_add.this_brain(registry):
            p = plan(registry, args.old, args.new)
            if args.apply:
                for f, (text, nl) in p.texts.items():
                    notes.write(f, text, nl)
            lines = render(p, args.apply)
            if args.apply:
                project_add.log(registry, ["brain", "project", "rename", args.old, args.new, "--apply"], 0,
                                time.monotonic() - t0, "\n".join(lines) + "\n")
    except (project_add.AddError, graph.GraphError) as exc:
        print(f"brain project rename: {exc}")
        return 2
    print("\n".join(lines))
    return 0
