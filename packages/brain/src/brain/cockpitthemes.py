"""The cockpit's own themes (wi-brain-tui-themes, UX-6; wi-brain-tui-accessibility): the high-contrast one it ships, and
those the owner imports from a file into ``<BRAIN_HOME>/themes/``, one a file.

A theme file is YAML: ``v: 1``, ``name``, ``dark`` and colours (``primary`` alone is asked for; the others follow from
it). ``templates/cockpit-theme.yaml`` is a whole one with what each field colours; the import's dialog copies it beside
the others to start from. A file is checked before it is kept: known fields, colours that are colours, a name that is no
theme of Textual's. One that no longer reads is left out, with why.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from . import graph, paths

V = 1
DIR = "themes"
TEMPLATE = Path(__file__).parent / "templates" / "cockpit-theme.yaml"
START = "my-theme.yaml"   # the template's copy, to be changed then imported
COLOURS = ("primary", "secondary", "accent", "warning", "error", "success", "foreground", "background", "surface", "panel")
FAVOURITES = 3   # « Préféré 1, 2, 3 », each on its key
MAX = 64 * 1024
_NAME = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
_COLOUR = re.compile(r"^(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|ansi_[a-z_]+|[a-z]{3,20})$")
HIGH_CONTRAST = {"v": 1, "name": "high-contrast", "dark": True, "primary": "#ffff00", "secondary": "#00ffff",
                 "accent": "#00ffff", "warning": "#ffd700", "error": "#ff8080", "success": "#00ff00",
                 "foreground": "#ffffff", "background": "#000000", "surface": "#000000", "panel": "#1a1a1a"}


class ThemeError(ValueError):
    """Why a theme file is refused."""


def _coloured(text) -> bool:
    """Whether Textual draws it: an unknown name would stop the cockpit, now and at each start that restores it."""
    if not isinstance(text, str) or not _COLOUR.match(text):
        return False
    try:
        from textual.color import Color, ColorParseError
    except ImportError:   # no cockpit to draw it here: checked again where there is one
        return True
    try:
        Color.parse(text)
    except ColorParseError:
        return False
    return True


def folder() -> Path:
    return paths.brain_home() / DIR


def check(data) -> dict:
    """A theme file's content, checked; ThemeError says what is wrong with it."""
    if not isinstance(data, dict):
        raise ThemeError("not a theme: name, dark and colours are expected")
    if data.get("v", V) != V:
        raise ThemeError(f"v {data.get('v')}: this engine reads v {V}")
    extra = sorted(str(k) for k in data if k not in ("v", "name", "dark", *COLOURS))
    if extra:
        raise ThemeError(f"no such field: {', '.join(extra)} (known: name, dark, {', '.join(COLOURS)})")
    if not isinstance(data.get("name"), str) or not _NAME.match(data["name"]):
        raise ThemeError("name: lower-case letters, digits and dashes, a letter first")
    if not isinstance(data.get("dark", True), bool):
        raise ThemeError("dark: true or false")
    if not data.get("primary"):
        raise ThemeError("primary: a colour is needed")
    for k in COLOURS:
        if k in data and not _coloured(data[k]):
            raise ThemeError(f"{k}: {data[k]!r} is not a colour (\"#rrggbb\" in quotes, or a name)")
    return {"v": V, "name": data["name"], "dark": data.get("dark", True), **{k: data[k] for k in COLOURS if k in data}}


def read(path: Path) -> dict:
    try:
        if path.stat().st_size > MAX:
            raise ThemeError(f"{path}: over {MAX // 1024} KB, not a theme")
        return check(graph.load_yaml(path.read_text(encoding="utf-8")))
    except ThemeError as exc:
        raise ThemeError(str(exc) if str(exc).startswith(f"{path}: ") else f"{path}: {exc}") from None
    except OSError as exc:
        raise ThemeError(f"{path}: {exc.strerror or exc}") from None
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ThemeError(f"{path}: not YAML: {str(exc).splitlines()[0]}") from None


def load() -> tuple[list[dict], list[str]]:
    """The shipped theme and the imported ones, then why a file was left out."""
    out, notes = {HIGH_CONTRAST["name"]: HIGH_CONTRAST}, []
    for f in sorted(folder().glob("*.yaml")) if folder().is_dir() else ():
        if f.name == START:
            continue
        try:
            t = read(f)
        except ThemeError as exc:
            notes.append(str(exc))
            continue
        if t["name"] in out:
            notes.append(f"{f}: a second theme named {t['name']}")
            continue
        out[t["name"]] = t
    return list(out.values()), notes


def add(source: str, taken: tuple = ()) -> dict:
    """Import a theme file into ``<BRAIN_HOME>/themes/``: checked, then kept under its name (the same name again replaces
    it). ``taken``: the names of the themes that are not the owner's."""
    path = Path(source.strip().strip("\"'")).expanduser()
    t = read(path)
    if t["name"] in taken or t["name"] == HIGH_CONTRAST["name"]:
        raise ThemeError(f"{t['name']}: a theme of the cockpit has that name; give yours another")
    folder().mkdir(parents=True, exist_ok=True)
    (folder() / f"{t['name']}.yaml").write_text(yaml.safe_dump(t, sort_keys=False, allow_unicode=True), encoding="utf-8",
                                                newline="\n")
    return t


def start() -> Path:
    """The template copied beside the themes, to be changed; one already there is kept."""
    f = folder() / START
    if not f.exists():
        folder().mkdir(parents=True, exist_ok=True)
        f.write_text(TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    return f


def favourites(saved) -> dict[str, str]:
    """tui.json's ``settings.favourites``: {"1": theme, ...}."""
    return {k: v for k, v in (saved if isinstance(saved, dict) else {}).items()
            if k in map(str, range(1, FAVOURITES + 1)) and isinstance(v, str) and v}
