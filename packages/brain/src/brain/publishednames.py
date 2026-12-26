"""A private name that is a common word (wi-brain-private-name-common-word-warn, wi-brain-public-derive-public-repos):
what ``brain project add`` and ``brain check --all`` warn about before a name of the registry stops a public repo.

A project's name, its aliases and its repos join the public check's denied terms by themselves (brain.denylist). When
the name is a word of the engine (a typology: ``research``; a template: ``service``), or one that a public repo of
config.json ``public.repos`` already publishes, every push to that repo is refused from the day the entry reaches
main. So the warning comes first: which word it is, or which public repos hold it, how many times and where. It is a
warning, never a refusal: the owner may keep the name, and either rename the project or, when the name is public, name
it under ``public.public_names`` with its reason. Zero token; the public repos are read in the checkouts the registry
names, at their default branch as last fetched (git grep), never on the network.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from . import boundary, config

SHOWN = 3   # the places a warning names; it counts the rest


def engine_words() -> dict[str, str]:
    """{the word's key: what it is} of the engine's own words a project could be named after."""
    from . import denylist, init, typologies
    out = {denylist.key(t): "a typology" for t in typologies.load(config.Config(None, Path("."), {})).typologies}
    for d in Path(str(init.TEMPLATES)).iterdir():
        if d.is_dir() and not d.name.startswith("_") and (d / "template.yaml").is_file():
            out.setdefault(denylist.key(d.name), "a template")
    return out


def checkouts(cfg: config.Config) -> list[tuple[str, Path]]:
    """(owner/name, top) of each public repo the registry names that is on this machine."""
    from . import privatecopy, public
    seen: dict[str, Path] = {}
    for entry in privatecopy._registry(cfg):
        for r in entry:
            if r.top and public.is_public(r.slug, cfg):
                seen.setdefault(r.slug, r.top)
    return sorted(seen.items())


def _grep(top: Path, names: list[str]) -> list[tuple[str, int, str]]:
    """(path, line, text) of the lines of ``top``'s default branch that may hold one of ``names``."""
    from . import privatecopy
    ref = next((r for r in (privatecopy.published_ref(top, "origin"),) if r), "HEAD")
    body = "|".join("[-_ ]*".join(re.sub(r"([^A-Za-z0-9])", r"\\\1", p) for p in boundary.SEPARATORS.split(n) if p)
                    for n in names)
    p = subprocess.run(["git", "-C", str(top), "grep", "-z", "-n", "-I", "-i", "-E", "-e", body, ref, "--"],
                       capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
    out = []
    for line in p.stdout.decode("utf-8", "replace").split("\n") if p.returncode == 0 else []:
        m = re.match(r"([^\0]*)\0(\d+)[\0:](.*)", line)
        if m:
            out.append((m[1].removeprefix(f"{ref}:"), int(m[2]), m[3]))
    return out


def published(cfg: config.Config, names: list[str]) -> dict[str, list[tuple[str, int, list[str]]]]:
    """{name: [(public repo, its lines that hold the name, the first places)]}, read as the public check reads: whole
    words in every spelling, ``public.allow`` and the public names left out."""
    from . import public
    out: dict[str, list[tuple[str, int, list[str]]]] = {}
    if not names:
        return out
    known = public.Rules([], [boundary.glob_regex(g) for g in config.allowed(cfg)], [], [], [],
                         public=public.public_regex(public.public_names(cfg)))
    rx = {n: boundary.term_regex(n) for n in names}
    for slug, top in checkouts(cfg):
        found: dict[str, list[str]] = {}
        for path, n, text in _grep(top, names):
            if known.allowed(path):
                continue
            flat = text.replace("\\", "/")
            for name in names:
                if known.denied(rx[name], flat):
                    found.setdefault(name, []).append(f"{path}:{n}")
        for name, places in found.items():
            out.setdefault(name, []).append((slug, len(places), places[:SHOWN]))
    return out


def warnings(cfg: config.Config, names: list[str] | None = None) -> list[str]:
    """One line per name (default: every project name public.derive denies) that is a word of the engine or that a
    public repo already publishes; [] for a brain with no public repo, or whose public.derive leaves projects out."""
    from . import denylist, privatecopy, public
    if not public.public_repos(cfg) or "projects" not in denylist.sources(cfg):
        return []
    try:
        never = denylist.never_derived(cfg)
        picked = [t for _, t in denylist.declared(cfg, ("projects",))] if names is None else \
            [n for n in dict.fromkeys(names) if len(n) >= denylist.MIN_LEN and denylist.key(n) not in never]
        held = published(cfg, picked)
    except (denylist.DeriveError, privatecopy.CopyError, OSError, subprocess.SubprocessError) as exc:
        return [f"public: the public repos were not searched for the projects' names ({type(exc).__name__}: {exc})"]
    words, out = engine_words(), []
    for name in picked:
        why = [f"it is one of the engine's own words ({words[denylist.key(name)]})"] if denylist.key(name) in words else []
        why += [f"{slug} publishes it already, on {n} line(s) ({', '.join(places)}{', ...' if n > len(places) else ''})"
                for slug, n, places in held.get(name, [])]
        if why:
            out.append(f"public: the project name {name!r} is a denied term of every public repo, and {'; '.join(why)}: "
                       "rename the project, or name it under config.json public.public_names with its reason if it is "
                       "public")
    return out
