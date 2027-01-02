"""What each command does, declared by its module (wi-brain-cli-surface-declarations): the reader of ``DECLARE``, its
check, and the table ``brain mcp tools --all`` prints.

A command module states it in a plain table beside ``ORDER`` and ``USAGE``::

    DECLARE = {
        "queue": {"kind": "read", "expose": "records"},
        "queue add": {"kind": "write", "flags": {"--dry-run": "read"}, "expose": "records"},
        "queue apply": {"kind": "owner"},
    }

A key is a **form**, its full path as typed, never an alias: a leaf of the parser, a group that also runs with no
subcommand, or a **split value**, a path and one of the choices of its first argument (``usage allow``), where the
value changes the kind. The fields:

- ``kind``: one of :data:`KINDS`, weakest first. Only the first two are offered to another agent;
- ``flags``: {option: the kind the form takes with it}, stronger or weaker;
- ``expose``: a family of :data:`FAMILIES`, or ``"no: <reason>"``. Left out where the reason is derived: a kind that
  is never offered, a command under a prefix of brain.mcpguards;
- ``output``: ``json`` or ``text``; left out, ``json`` when the form has a ``--json`` of its own;
- ``hide``: the options its tool never shows, whatever they do (another project's text, any folder of the machine, an
  option that only serves one left out); the forms under it hide them too;
- ``long``: its slowest form may pass the default deadline of a tool call;
- ``runs``: it starts a command line written in a project's files or in config.json, or imports a project's plugin.

The table says what is **offered**, never what is allowed: brain.mcpguards judges the real call. A form that is not
declared, or declared with something this engine does not know, still runs and is not offered, its reason shown; the
registry's test refuses it (brain.commands._registry.undeclared). What is the owner's has one source, brain.gestures:
:func:`faults` holds each form and option to it, both ways.

``DECLARE`` ships with its reader, so it carries no version; a project's own command module (brain.plugins) may be
written for another engine, and says so by ``DECLARE_V`` (absent: 1).
"""

from __future__ import annotations

import argparse
import contextlib
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from types import ModuleType

V = 1                 # DECLARE's fields, and the document `brain mcp tools --all --json` prints
FORMAT = "cli-leaves"
KINDS = ("read", "propose", "write", "owner", "interactive", "hook")   # weakest first
OFFERED = ("read", "propose")
FAMILIES = ("core", "graph", "records", "audit", "agents", "machine")
FIELDS = ("kind", "flags", "hide", "expose", "output", "long", "runs")
OUTPUTS = ("json", "text")
STATES = ("served", "ready", "waits", "closed")
# The keys of a form in the document `brain mcp tools --all --json` prints
KEYS = ("module", "state", "tool", "kind", "flags", "toolset", "reason", "output", "long", "runs", "offers")
NO = "no:"
# The options a read must mention in its flags, as a read too: their name says that they may change something
WATCHED = ("--write", "--apply", "--out", "--record", "--accept", "--personal", "--delete", "--reset", "--seen",
           "--rescan", "--identity", "--unstage", "--propose", "--init", "--notify", "--hook", "--tick", "--public",
           "--interactive", "--wait", "--observe", "--commit", "--set", "--backfill", "--clear")
# The options that may read past the project here, the personal sphere included: an offered form hides each, or says in
# its flags that it reads no other project
ACROSS = ("--all", "--scope", "--deny")
CLOSED = {"owner": "the owner's", "interactive": "it holds a terminal or runs until it is stopped",
          "hook": "a hook's entry, which nobody calls"}
NOT_DECLARED = "not declared"
WAITS = "a write waits for the client's attribution"


@dataclass(frozen=True)
class Form:
    """One way to run a command, as its parser and its module's DECLARE give it."""
    path: str
    module: str
    options: tuple[str, ...] = ()       # its own option strings
    above: tuple[str, ...] = ()         # the options of the groups above it, which may come before its name
    args: tuple[str, ...] = ()          # its positionals, <name>
    spellings: tuple[tuple[str, ...], ...] = ()   # the option strings of each option, its own and those above
    values: tuple[str, ...] = ()        # the choices of its first positional, when the table splits none
    declared: bool = False
    kind: str = ""                      # '' when none can be told
    flags: dict[str, str] = field(default_factory=dict)   # its own, over those of the forms above it
    family: str = ""
    reason: str = ""                    # why it is not offered; '' when it is, or waits
    hide: tuple[str, ...] = ()          # the options its tool never shows
    output: str = "text"
    long: bool = False
    runs: bool = False
    faults: tuple[str, ...] = ()

    @property
    def toolset(self) -> str:
        """``<family>`` for a read, ``<family>-<kind>`` else: a consent given for reads never covers a write."""
        if self.reason or not self.family:
            return ""
        return self.family if self.kind == "read" else f"{self.family}-{self.kind}"

    @property
    def offers(self) -> tuple[str, ...]:
        """What its tool shows: its arguments, and its options but those stronger than its kind and those hidden."""
        if self.reason or self.kind not in OFFERED:
            return ()
        top = KINDS.index(self.kind)
        return tuple(sorted([*self.args, *(o for o in self.options if o not in self.hide
                                           and KINDS.index(self.flags.get(o, "read")) <= top)]))

    def row(self) -> dict:
        """What the declaration says, resolved: the lock's entry."""
        return {"kind": self.kind, "flags": dict(sorted(self.flags.items())), "toolset": self.toolset,
                "reason": self.reason, "output": self.output, "long": self.long, "runs": self.runs,
                "offers": list(self.offers)}


# --- the parser's forms ---------------------------------------------------------------------------------------------

def _parsers(parser: argparse.ArgumentParser, path: str = "",
             above: tuple[argparse.ArgumentParser, ...] = ()) -> Iterator[tuple]:
    """(path, parser, the parsers above it) for each form under ``parser``, which is none itself; an alias is its
    command, a group whose subcommand is required is no form."""
    seen: set[int] = set()
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        for name, sub in action.choices.items():
            if id(sub) in seen:   # an alias comes after the name it stands for
                continue
            seen.add(id(sub))
            here = f"{path} {name}".strip()
            groups = [a for a in sub._actions if isinstance(a, argparse._SubParsersAction)]
            if not any(g.required for g in groups):
                yield here, sub, above
            yield from _parsers(sub, here, (*above, sub))


def _options(parser: argparse.ArgumentParser) -> tuple[str, ...]:
    return tuple(o for a in parser._actions if not isinstance(a, argparse._HelpAction) for o in a.option_strings)


def _spellings(parser: argparse.ArgumentParser) -> tuple[tuple[str, ...], ...]:
    return tuple(tuple(a.option_strings) for a in parser._actions if a.option_strings)


def _positionals(parser: argparse.ArgumentParser) -> list[argparse.Action]:
    return [a for a in parser._actions if not a.option_strings and not isinstance(a, argparse._SubParsersAction)]


def _table(mod: ModuleType) -> dict:
    table = getattr(mod, "DECLARE", None)
    return table if isinstance(table, dict) else {}


def _module_faults(mod: ModuleType) -> str:
    """Why none of a module's forms can be read: a table of another shape or of a newer engine; else ''."""
    if not isinstance(getattr(mod, "DECLARE", {}), dict):
        return "DECLARE is not a table"
    v = getattr(mod, "DECLARE_V", V)
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:
        return f"DECLARE_V {v!r} is not a version"
    if v > V:
        return f"{_name(mod)}: DECLARE v{v} is a newer brain's, this one reads v{V}: brain update"
    return ""


def _name(mod: ModuleType) -> str:
    return mod.__name__.rsplit(".", 1)[-1]


def forms(mod: ModuleType, parser: argparse.ArgumentParser, project: str = "") -> list[Form]:
    """Each form that ``mod`` gives ``parser``, which holds its parsers alone, in the parser's order. ``project``: the
    one whose plugin ``mod`` is, its name typed before the path."""
    table, broken, out = _table(mod), _module_faults(mod), []
    for path, sub, above in _parsers(parser):
        up = tuple(o for p in above for o in _options(p))
        parents = [" ".join(path.split(" ")[:n]) for n in range(1, path.count(" ") + 1)]
        args = _positionals(sub)
        values = [str(c) for c in args[0].choices] if args and args[0].choices else []
        split = [v for v in values if f"{path} {v}" in table]
        shown = args[1:] if split else args   # a split value is a form of its own, never an argument of the others
        for key in (path, *(f"{path} {v}" for v in (values if split else ()))):
            over = [*parents, path] if key != path else parents
            out.append(_form(mod, key, table, over, broken, project, options=_options(sub), above=up,
                             args=tuple(f"<{a.dest}>" for a in shown), values=() if split else tuple(values),
                             spellings=tuple(g for p in (sub, *above) for g in _spellings(p))))
    return out


def _form(mod: ModuleType, path: str, table: dict, over: list[str], broken: str, project: str,
          **parsed: tuple) -> Form:
    """The form ``path`` resolved from its entry; its faults kept, and the first one its reason. ``parsed``: what its
    parser gives (:class:`Form`'s options, above, args, spellings, values)."""
    entry = table.get(path)
    options, above = parsed["options"], parsed["above"]
    base = {"path": path, "module": _name(mod), **parsed,
            "output": "json" if "--json" in options else "text"}
    if broken:
        return Form(**base, reason=broken, faults=(broken,))
    if entry is None:
        return Form(**base, reason=NOT_DECLARED)
    if not isinstance(entry, dict):
        return Form(**base, declared=True, reason="its entry is not a table", faults=("its entry is not a table",))
    wrong = _shape(path, entry, {*options, *above})
    kind = entry.get("kind") if isinstance(entry.get("kind"), str) and entry.get("kind") in KINDS else ""
    flags: dict[str, str] = {}
    for key in over if kind else ():   # an option of a form above it may come before its name: it never weakens it
        flags.update({o: max(k, kind, key=KINDS.index) for o, k in _flags(table.get(key)).items()
                      if o in (*options, *above)})
    flags.update(_flags(entry))
    for names in parsed["spellings"]:   # -w is --write: one option, one kind
        given = max((flags[o] for o in names if o in flags), key=KINDS.index, default="")
        for o in names if given else ():
            opposite = o.startswith("--no-") and f"--{o[5:]}" in names   # --no-x undoes --x: never weaker than the form
            flags.setdefault(o, max(given, kind, key=KINDS.index) if opposite and kind else given)
    named = {o for key in (*over, path) for o in _hidden(table.get(key))}
    hide = tuple(sorted({o for names in parsed["spellings"] if named & set(names) for o in names}))
    expose = entry.get("expose")
    derived = _derived(f"{project} {path}".strip(), kind)
    reason = derived
    if not derived and kind:
        if expose is None:
            wrong.append("no expose: a family, or 'no: <reason>'")
        elif isinstance(expose, str) and expose.startswith(NO):
            reason = expose.removeprefix(NO).strip()
    output = entry.get("output")
    return Form(**{**base, "output": output if isinstance(output, str) and output in OUTPUTS else base["output"]},
                declared=True, kind=kind, flags=flags, hide=hide,
                family=expose if isinstance(expose, str) and expose in FAMILIES else "",
                reason=wrong[0] if wrong else reason, long=entry.get("long") is True, runs=entry.get("runs") is True,
                faults=tuple(wrong))


def _flags(entry) -> dict[str, str]:
    """An entry's flags that name a kind this engine knows."""
    flags = entry.get("flags") if isinstance(entry, dict) else None
    return {o: k for o, k in flags.items() if isinstance(k, str) and k in KINDS} if isinstance(flags, dict) else {}


def _hidden(entry) -> tuple[str, ...]:
    """The options an entry hides."""
    hide = entry.get("hide") if isinstance(entry, dict) else None
    return tuple(o for o in hide if isinstance(o, str)) if isinstance(hide, (list, tuple)) else ()


def _derived(path: str, kind: str) -> str:
    """Why a form is never offered whatever its ``expose``: its kind, or a prefix of brain.mcpguards."""
    if kind in CLOSED:
        return CLOSED[kind]
    from .. import mcpguards   # here: only the check and the table need the guards
    words = tuple(path.split(" "))
    prefix = next((g for g in mcpguards.OWNER_GESTURES if words[:len(g)] == g), None)
    return f"the MCP guards refuse brain {' '.join(prefix)}" if prefix else ""


def _shape(path: str, entry: dict, known: set[str]) -> list[str]:
    """What is wrong in an entry read alone: a field, a value or an option this engine does not know."""
    wrong = []
    kind, flags, expose = entry.get("kind"), entry.get("flags", {}), entry.get("expose")
    if "kind" not in entry:
        wrong.append("no kind")
    elif not isinstance(kind, str) or kind not in KINDS:
        wrong.append(f"kind {kind!r} is none of {', '.join(KINDS)}")
    unknown = sorted(str(f) for f in entry if f not in FIELDS)
    if unknown:
        wrong.append(f"unknown field {', '.join(unknown)}: it may narrow who calls it")
    if not isinstance(flags, dict):
        wrong.append("flags is not a table")
        flags = {}
    for option, to in flags.items():
        if not isinstance(to, str) or to not in KINDS:
            wrong.append(f"{option} is {to!r}, none of {', '.join(KINDS)}")
        if option not in known:
            wrong.append(f"its flags name {option}, which its parser does not have")
    hide = entry.get("hide", ())
    if not isinstance(hide, (list, tuple)):
        wrong.append("hide is not a list of options")
    else:
        wrong += [f"it hides {o!r}, which its parser does not have" for o in hide if o not in known]
    if expose is not None and expose not in FAMILIES:
        if not isinstance(expose, str) or not expose.startswith(NO):
            wrong.append(f"expose {expose!r} is no family ({', '.join(FAMILIES)}), nor 'no: <reason>'")
        elif not expose.removeprefix(NO).strip():
            wrong.append("expose 'no:' gives no reason")
    if "output" in entry and entry["output"] not in OUTPUTS:
        wrong.append(f"output {entry['output']!r} is none of {', '.join(OUTPUTS)}")
    for name in ("long", "runs"):
        if not isinstance(entry.get(name, False), bool):
            wrong.append(f"{name} {entry[name]!r} is not True or False")
    return wrong


# --- what a real call is --------------------------------------------------------------------------------------------

def _named(word: str, known: Iterable[str]) -> list[str]:
    """The options ``word`` may be, as argparse reads it: itself, else every one it abbreviates, a value after ``=``
    or glued to a short option left out."""
    known = list(known)
    opt = word.split("=", 1)[0]
    if opt in known:
        return [opt]
    if opt.startswith("--"):
        return [o for o in known if len(opt) > 2 and o.startswith(opt)]
    return [o for o in known if len(o) == 2 and word.startswith(o)]


def kind_of(form: Form, words: Iterable[str]) -> str:
    """The kind of the call of ``form`` with ``words`` (options and values): the strongest its options give, else the
    form's own; '' when the form is not declared or has a fault, so its caller decides."""
    if not form.declared or form.faults:
        return ""
    given = [form.flags[o] for w in words if w.startswith("-") for o in _named(w, (*form.options, *form.above))
             if o in form.flags]
    return max(given, key=KINDS.index) if given else form.kind


# --- the check ------------------------------------------------------------------------------------------------------

def faults(mod: ModuleType, parser: argparse.ArgumentParser) -> list[str]:
    """What is wrong in a module's DECLARE, one line each, the line to paste for a form it forgets; none for a module
    with no DECLARE, until every module has one."""
    if not hasattr(mod, "DECLARE"):
        return []
    name, broken = _name(mod), _module_faults(mod)
    if broken:
        return [f"{name}: {broken}"]
    every = forms(mod, parser)
    wrong = []
    for f in every:
        if not f.declared:
            wrong.append(f"{name}: {f.path!r} is not declared. Add to DECLARE in commands/{name}.py:\n"
                         f'       "{f.path}": {{"kind": "<{"|".join(KINDS)}>", "expose": "<family>"}},')
            continue
        wrong += [f"{name}: {f.path!r}: {w}" for w in f.faults]
        if f.kind in OFFERED:
            wrong += [f"{name}: {f.path!r} is a {f.kind} with {o}, which its flags do not mention"
                      for o in f.options if o in WATCHED and o not in f.flags and o not in f.hide]
            wrong += [f"{name}: {f.path!r} is offered with {o}, which may read other projects: hide it, or name it in "
                      "its flags when it reads this one alone"
                      for o in f.options if not f.reason and o in ACROSS and o not in f.flags and o not in f.hide]
        wrong += [f"{name}: {line}" for line in _against_gestures(f)]
    paths = {f.path for f in every}
    return wrong + [f"{name}: DECLARE names {key!r}, which its parser does not have"
                    for key in mod.DECLARE if key not in paths]


def _against_gestures(f: Form) -> list[str]:
    """Where a form and brain.gestures, the one list of what is the owner's, disagree."""
    from .. import gestures

    def owners(*more: str) -> bool:
        return gestures.match(["brain", *f.path.split(" "), *more], wide=False) is not None

    def owners_option(option: str) -> bool:   # by any of its spellings
        return any(owners(o) for o in next((g for g in f.spellings if option in g), (option,)))

    if not f.kind:
        return []
    bare, out = owners(), []
    if bare and f.kind != "owner":
        out.append(f"{f.path!r} is the owner's in brain.gestures, declared {f.kind}")
    for option in f.options:
        kind, match = f.flags.get(option, f.kind), owners_option(option)
        if match and kind != "owner":
            out.append(f"{f.path!r} with {option} is the owner's in brain.gestures, declared {kind}")
        elif not match and kind == "owner":
            out.append(f"{f.path!r} with {option} is declared the owner's, and no gesture of brain.gestures says so")
    if f.kind == "owner" and not bare and not any(owners_option(o) for o in f.options):
        out.append(f"{f.path!r} is declared the owner's, and no gesture of brain.gestures says so")
    for value in f.values if f.kind not in CLOSED else ():
        kind, why = "owner", "the owner's in brain.gestures"
        if not owners(value):   # a prefix of the MCP guards alone is no gesture: the value is closed as a write
            kind, why = "write", "" if _derived(f.path, "") else _derived(f"{f.path} {value}", "")
        if why:
            out.append(f"{f.path!r} takes {value!r}, which a form of its own must name ({why}). Add to DECLARE:\n"
                       f'       "{f.path} {value}": {{"kind": "{kind}"}},')
    return out


# --- brain mcp tools --all ------------------------------------------------------------------------------------------

def leaves(mods: Iterable[ModuleType] | None = None) -> list[Form]:
    """Every form of brain's command line, in its order (``mods``: those modules' alone), with the --project that
    brain.cli adds after a subcommand."""
    from .. import cli
    from . import _registry
    out = []
    for mod in _registry.load() if mods is None else mods:
        parser = argparse.ArgumentParser()
        mod.register(parser.add_subparsers(), _registry.Context("", ""))
        cli._project_after(parser, set(getattr(mod, "NO_PROJECT", ())))
        out += forms(mod, parser)
    return out


def surface() -> dict[str, dict]:
    """The lock of the contract ``cli-leaves``: under ``""``, the document's keys and the names of the states; then the
    declared forms, so an option added to an offered form shows in a PR as a change of its ``offers``. A module with no
    DECLARE yet has no entry."""
    from . import _registry
    return {"": {"keys": list(KEYS), "states": list(STATES)}} | {
        f.path: f.row() for f in leaves(m for m in _registry.load() if hasattr(m, "DECLARE"))}


def tool_name(path: str) -> str:
    """The name of the tool that runs a form: ``item show``, ``brain_item_show``."""
    return "brain_" + path.replace(" ", "_").replace("-", "_")


def state(f: Form, served: Iterable[str]) -> tuple[str, str]:
    """(its state, why): ``served`` (a tool of the server runs it today), ``closed``, ``waits`` (a write) or
    ``ready`` (offered, no tool yet)."""
    if tool_name(f.path) in served:
        return "served", f.reason
    if f.reason:
        return "closed", f.reason
    return ("ready", "") if f.kind in OFFERED else ("waits", WAITS)


def document(root=None, load: bool = False) -> dict:
    """``brain mcp tools --all --json`` (``cli-leaves``, v1): each form and its state, the server's own tools that run
    no form, then the projects' commands. ``load`` imports each project's plugin, which runs its code; else one closed
    row names it."""
    from .. import mcpserver
    served = {t.name: t for t in mcpserver.TOOLS if t.argv}
    rows = {}
    for f in leaves():
        what, why = state(f, served)
        rows[f.path] = {"module": f.module, "state": what, "tool": tool_name(f.path) if what == "served" else "",
                        **f.row(), "reason": why}
        if what == "served" and not f.declared:   # the server's own word, until the module has its table
            rows[f.path] |= {"kind": served[tool_name(f.path)].kind, "reason": ""}
    for t in mcpserver.TOOLS:
        if t.func:
            rows[t.name] = {"module": "", "state": "served", "tool": t.name,
                            **Form(t.name, "", kind=t.kind, args=tuple(f"<{p}>" for p in t.properties)).row()}
    rows.update(_plugged(root, load))
    return {"v": V, "leaves": rows}


def _plugged(root, load: bool) -> dict[str, dict]:
    """The commands of the projects that plug theirs (brain.plugins), each path after its project's name; one closed
    row for a plugin not imported (without ``load``), with no parser to read, or that does not load. What a plugin
    prints as it loads goes to stderr: stdout is the document's."""
    from .. import plugins
    from . import _registry
    rows: dict[str, dict] = {}
    try:
        plugged = plugins.declared(root)
    except Exception:  # noqa: BLE001 - an unreadable registry has its own check
        return rows

    def closed(name: str, why: str) -> dict:
        return {"module": name, "state": "closed", "tool": "", **Form(name, name, reason=why).row()}

    for name, ref in plugged.items():
        if not load:
            rows[name] = closed(name, "a project's plugin, not read: --plugins imports it, which runs its code")
            continue
        try:
            with contextlib.redirect_stdout(sys.stderr):
                obj = plugins.resolve(ref)
                if plugins.shape(obj) != "module":
                    rows[name] = closed(name, "a plugin with no parser to read")
                    continue
                parser = argparse.ArgumentParser()
                obj.register(parser.add_subparsers(), _registry.Context("", ""))
            for f in forms(obj, parser, name):
                what, why = state(f, ())
                rows[f"{name} {f.path}"] = {"module": name, "state": what, "tool": "", **f.row(), "reason": why}
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - a plugin's error is its own
            rows[name] = closed(name, f"its plugin does not load: {type(exc).__name__}")
    return rows


def render(doc: dict) -> list[str]:
    """``brain mcp tools --all``: one line per form, then the count of each state."""
    rows = doc["leaves"]
    width = max(map(len, rows), default=0)
    count: dict[str, int] = {}
    lines = []
    for path, r in rows.items():
        count[r["state"]] = count.get(r["state"], 0) + 1
        what = f"{r['state']:<6} {r['kind'] or '-':<11} {r['toolset'] or '-':<16}"
        lines.append(f"{path:<{width}}  {what} {r['reason']}".rstrip())
    total = ", ".join(f"{count[s]} {s}" for s in STATES if s in count)
    return [*lines, "", f"{len(rows)} forms: {total}"]


def all_faults() -> list[str]:
    """Every declared module's faults (:func:`faults`), its own forms alone."""
    from . import _registry
    out = []
    for mod in _registry.load():
        parser = argparse.ArgumentParser()
        mod.register(parser.add_subparsers(), _registry.Context("", ""))
        out += faults(mod, parser)
    return out
