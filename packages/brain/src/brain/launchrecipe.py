"""The launch recipe (wi-brain-launch-recipe; docs/launch.md): a machine's entry in config.json, ``hosts.<machine>``, read
and checked. brain.launch settles the machine from it; brain config --check and brain check say what is wrong in one.

Every key is optional, and one this engine does not know is a newer brain's, ignored here (the schema, closed, refuses
it in strict mode). A value of another kind is a :class:`RecipeError`, never a guess. The entry holds no secret:
``github`` is the kind of credential, never one."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import config, machine, projects

CLAUDE = "claude-code"
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
KEYS = {"profile", "projects", "harnesses", "schedules", "github", "item", "install"}   # the recipe's, in the entry


class RecipeError(ValueError):
    """A recipe that cannot be read: brain config --check says the same (exit 2)."""


# --- the recipe ---

@dataclass(frozen=True)
class Install:
    """A project's own install command: ``argv`` changes nothing, ``argv`` and ``apply`` does it, and ``expect`` is
    what the first prints once nothing is left."""
    name: str
    project: str
    argv: tuple[str, ...]
    expect: str
    apply: tuple[str, ...] = ("--apply",)
    about: str = ""


@dataclass(frozen=True)
class Recipe:
    machine: str
    declared: bool = False                  # an entry of hosts names this machine
    profile: dict | None = None
    projects: tuple[str, ...] = ()          # beside the registry's own
    harnesses: tuple[str, ...] = (CLAUDE,)
    schedules: bool = True
    github: str = ""                        # login, token, or '': what the system says (brain.launch._login)
    item: str = ""
    install: tuple[Install, ...] = ()


def _strings(value, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise RecipeError(f"{where}: a list of texts")
    bad = next((v for v in value if CONTROL.search(v)), None)
    if bad is not None:
        raise RecipeError(f"{where}: {bad!r} holds a control character (a newline, a tab)")
    return tuple(value)


def _install(value, where: str) -> Install:
    if not isinstance(value, dict):
        raise RecipeError(f"{where}: an object (name, project, argv, expect)")
    name, project, expect = (value.get(k) for k in ("name", "project", "expect"))
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise RecipeError(f"{where}: name: lowercase letters, digits and dashes")
    if not isinstance(project, str) or not project:
        raise RecipeError(f"{where}: project: a project of the registry")
    argv = _strings(value.get("argv"), f"{where}: argv")
    more = _strings(value["apply"], f"{where}: apply") if "apply" in value else Install.apply
    if not argv or not more:
        raise RecipeError(f"{where}: argv and apply hold a word at least")
    if all(w in argv for w in more):
        raise RecipeError(f"{where}: argv is the plan, which changes nothing: it holds {' '.join(more)}, what applies it")
    if not isinstance(expect, str) or not expect:
        raise RecipeError(f"{where}: expect: what its plan prints once nothing is left (a regular expression)")
    try:
        re.compile(expect, re.M)
    except re.error as exc:
        raise RecipeError(f"{where}: expect: {exc}") from None
    return Install(name, project, argv, expect, more, " ".join(str(value.get("about") or "").split()))


def profile_error(prof) -> str:
    """Why ``prof`` is no recipe's profile ('' when it is one): brain.tiers asks the same."""
    comps = prof.get("components", {}) if isinstance(prof, dict) else None
    if not isinstance(comps, dict) or prof.get("base", "default") not in ("lite", "default") \
            or not all(isinstance(v, bool) for v in comps.values()):
        return "base (lite or default) and components (true or false by name)"
    return ""


def recipe(data: dict | None, me: str) -> Recipe:
    """The recipe of the machine ``me`` in config.json's ``data``, each key it does not give at its default;
    :class:`RecipeError` for a value of another kind. A key this engine does not know is a newer brain's: ignored."""
    where = f"config.json hosts.{me}"
    hosts = machine.hosts(data)
    if me not in hosts:
        return Recipe(me)
    entry = hosts[me]
    if not isinstance(entry, dict):
        raise RecipeError(f"{where}: an object")
    out: dict = {"declared": True}
    if "profile" in entry:
        prof = entry["profile"]
        why = profile_error(prof)
        if why:
            raise RecipeError(f"{where}.profile: {why}")
        out["profile"] = prof
    for key in ("projects", "harnesses"):
        if key in entry:
            out[key] = tuple(dict.fromkeys(_strings(entry[key], f"{where}.{key}")))
    if "harnesses" in out and (not out["harnesses"] or not all(NAME.fullmatch(h) for h in out["harnesses"])):
        raise RecipeError(f"{where}.harnesses: one at least, each lowercase letters, digits and dashes")
    if "schedules" in entry:
        if not isinstance(entry["schedules"], bool):
            raise RecipeError(f"{where}.schedules: true or false")
        out["schedules"] = entry["schedules"]
    if "github" in entry:
        if entry["github"] not in ("login", "token"):
            raise RecipeError(f"{where}.github: login or token (the kind of credential, never one)")
        out["github"] = entry["github"]
    if "item" in entry:
        if not isinstance(entry["item"], str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", entry["item"]):
            raise RecipeError(f"{where}.item: a work item's id")
        out["item"] = entry["item"]
    if "install" in entry:
        if not isinstance(entry["install"], list):
            raise RecipeError(f"{where}.install: a list")
        out["install"] = tuple(_install(v, f"{where}.install[{i}]") for i, v in enumerate(entry["install"]))
        names = [i.name for i in out["install"]]
        twice = next((n for n in names if names.count(n) > 1), "")
        if twice:
            raise RecipeError(f"{where}.install: {twice} is declared twice")
    return Recipe(me, **out)


def check(cfg: config.Config) -> list[str]:
    """What is wrong in the machines' recipes that the schema does not say (brain config --check, brain check): a
    value the reader refuses, a project the registry does not load, an install command of a project the machine does
    not hold."""
    errors: list[str] = []
    known = own = None
    for me, entry in machine.hosts(cfg.data).items():
        if me != machine.normalize(me) and isinstance(entry, dict) and KEYS & set(entry):
            errors.append(f"config.json hosts.{me}: holds a recipe, and no machine has that name: write it "
                          f"{machine.normalize(me)!r}, as brain doctor prints it")
        try:
            r = recipe(cfg.data, me)
        except RecipeError as exc:
            errors.append(str(exc))
            continue
        if not (r.projects or r.install):
            continue
        if known is None:
            known, own = _registry(cfg.root)
        if known is None:   # no registry to judge against
            continue
        where = f"config.json hosts.{me}"
        errors += [f"{where}.projects: {n!r} is no project the registry loads (brain projects lists them)"
                   for n in r.projects if n not in known]
        errors += [f"{where}.install {i.name}: its project {i.project!r} is not one this machine holds: add it to "
                   f"{where}.projects" for i in r.install if i.project not in r.projects and i.project not in own]
    return errors


def _registry(root: Path | None) -> tuple[dict | None, set[str]]:
    """(the registry's projects, the names of those at the registry's own root); (None, {}) when it does not read."""
    f = projects.registry_file(root)
    if f is None or not f.is_file():
        return None, set()
    try:
        loaded = projects.load(root)
    except Exception:  # noqa: BLE001 - a broken registry is its own check's to say
        return None, set()
    here = _real(f.parent)
    return loaded, {n for n, p in loaded.items() if _real(p.root) == here}


def _real(p) -> str:
    return os.path.normcase(os.path.realpath(str(p)))


