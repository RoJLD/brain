"""Inline code (python -c, a heredoc fed to an interpreter) that may write a proof of the brain's home: the part of
brain.stampguard that reads code (wi-brain-guard-brain-home-stamps; docs/guards.md, « The proofs of the brain's home »).

Only code that has to do with a proof or a folder that holds one is judged. Python is read by its own parser, since most of
that code is a session's edit of another file whose text names a proof: each call that writes must have a target that leads
elsewhere, its names followed to what the code gives them; a target no one can read counts as a proof. The other languages, and Python that does
not parse, are refused as soon as they name a writer. A script file the session runs is a program: out of a hook's reach.
"""

from __future__ import annotations

import ast
import itertools
import os
import re

from . import guards as g
from . import paths, stamppaths
from .stamppaths import HOLDER, OUT, PROOF, UNKNOWN, UNREAD

NAME = "$__unread_name"   # a file's name no one can read: it holds no folder
MOST = 64   # the values of one expression: past it, no one knows
STEPS = 50_000   # the expressions read for one code: about a second

# --- Python ------------------------------------------------------------------------------------------------------------------

# os's and shutil's calls that write: which arguments they write, whether they take or land a folder whole
_FIRST, _SECOND, _ALL = slice(0, 1), slice(1, 2), slice(None)
_CALLS = {**dict.fromkeys(("remove", "unlink", "rmdir", "mkdir", "makedirs", "truncate", "chmod", "utime"), (_FIRST, False)),
          **dict.fromkeys(("rename", "replace", "renames", "symlink", "link", "move"), (_ALL, True)), "rmtree": (_FIRST, True),
          "copyfile": (_SECOND, False), **dict.fromkeys(("copy", "copy2", "copytree", "unpack_archive"), (_SECOND, True))}
# A path's own method that writes it (True: it takes a folder, and its argument is a path too)
_METHODS = {**dict.fromkeys(("write_text", "write_bytes", "touch", "unlink", "rmdir", "mkdir", "chmod"), False),
            **dict.fromkeys(("rename", "replace", "symlink_to", "hardlink_to"), True)}
_MODE = re.compile(r"[rbtU+]*[wax+][rwaxbtU+]*")   # a mode that writes; another text is a member's name (a zip's open)
_FUNCTIONS = re.compile(r"write_(?:atomic|json|text|bytes)")   # the engine's own (brain.stateio): (path, what it writes)
_COMMANDS = re.compile(r"system|popen|exec\w+|spawn\w+|Popen|run|call|check_call|check_output|getoutput")
# What gives back the path it is given, what joins its arguments, what lists a folder's files
_SAME = frozenset("""str expanduser expandvars abspath realpath resolve absolute fspath normpath as_posix sorted list tuple set reversed iter
    next strip enumerate items values keys split splitlines""".split())
_JOINS = frozenset(("join", "joinpath", "Path", "PurePath", "PosixPath", "WindowsPath"))
_LISTS = frozenset(("glob", "iglob", "rglob", "iterdir", "scandir", "walk"))


class TooLong(Exception):
    """A code whose names lead to one another past STEPS."""


class Python:
    """The writes of one Python text. ``kind(word, folder)`` tells what a path is, ``command(text)`` what a command does (''
    for nothing), ``argv`` the arguments the code is given."""

    def __init__(self, code: str, argv: list[str], kind, command):
        self.engine, self.argv, self.kind, self.command = stamppaths.engine(code), argv, kind, command
        self.nodes = list(ast.walk(ast.parse(code)))
        self.gives: dict[str, list[ast.AST]] = {}   # a name: the expressions the code gives it, wherever it does
        self.modules: dict[str, str] = {}           # a name: what it is imported from
        self.asking: dict[str, list[str]] = {}      # a name whose value is being read: what is known of it
        self.known: dict[str, list[str]] = {}       # a name whose values are settled
        self.cut: set[str] = set()                  # the names asked while their own values were being read
        self.steps = 0
        self.functions = {n.name for n in self.nodes if isinstance(n, ast.FunctionDef)}
        for node in self.nodes:
            self._learn(node)
        for node in self.nodes:   # once every name has what it is given
            if isinstance(node, (ast.For, ast.comprehension)):
                for each in self._items(node.iter) or [node.iter]:
                    self._give(node.target, each)

    def _learn(self, node: ast.AST) -> None:
        if isinstance(node, ast.Import):
            self.modules.update({a.asname or a.name.partition(".")[0]: a.name if a.asname else a.name.partition(".")[0] for a in node.names})
        elif isinstance(node, ast.ImportFrom):
            self.modules.update({a.asname or a.name: f"{node.module or ''}.{a.name}" for a in node.names})
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                self._give(target, node.value)
        elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)) and node.value is not None:
            self._give(node.target, node.value)
        elif isinstance(node, ast.AugAssign):
            self._give(node.target, node.value if isinstance(node.value, ast.List) else ast.BinOp(node.target, node.op, node.value))
        elif isinstance(node, ast.withitem) and node.optional_vars is not None:
            self._give(node.optional_vars, node.context_expr)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("append", "extend"):
            for value in node.args:   # files.append(x)
                self._give(node.func.value, value)
        elif isinstance(node, ast.FunctionDef):
            self._parameters(node)

    def _give(self, target: ast.AST, value: ast.AST) -> None:
        if isinstance(target, (ast.Tuple, ast.List)):
            same = isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts)
            for k, t in enumerate(target.elts):
                self._give(t, value.elts[k] if same else value)
        elif isinstance(target, ast.Subscript):
            self._give(target.value, ast.Dict([target.slice], [value]))   # out['x'] = ...
        elif isinstance(target, ast.Name):
            self.gives.setdefault(target.id, []).append(value)

    def _parameters(self, f: ast.FunctionDef) -> None:
        """A function's parameters: what the code's own calls of it, and their defaults, give them; unknown when it never calls it."""
        names = [a.arg for a in (*f.args.posonlyargs, *f.args.args, *f.args.kwonlyargs)]
        own = [n for n in self.nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == f.name]
        given = [*zip(reversed(names[:len(names) - len(f.args.kwonlyargs)]), reversed(f.args.defaults), strict=False),
                 *((name, ast.Constant(UNKNOWN)) for name in (() if own else names))]
        for call in own:
            given += [*zip(names, call.args, strict=False), *((k.arg, k.value) for k in call.keywords if k.arg in names)]
        for name, value in given:
            self.gives.setdefault(name, []).append(value)

    def _items(self, node: ast.AST, seen: tuple[str, ...] = ()) -> list[ast.AST] | None:
        """The items of the list an expression makes, or of those a name is given (a table's .items(), its pairs; a zip's); None
        for no list."""
        self._step()
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "items":
            held = node.func.value
            tables = self.gives.get(held.id, []) if isinstance(held, ast.Name) else [held]
            pairs = [x for t in tables for x in (zip(t.keys, t.values, strict=True) if isinstance(t, ast.Dict) else [(t.key, t.value)] if isinstance(t, ast.DictComp) else ())]
            return [ast.Tuple([k, v]) for k, v in pairs if k] or None
        if isinstance(node, ast.Call) and self._callee(node.func) == ("", "zip"):
            lists = [self._items(a, seen) for a in node.args]
            return [ast.Tuple(list(x)) for x in zip(*lists, strict=False)] if lists and None not in lists else None
        name = node.id if isinstance(node, ast.Name) and node.id not in seen else ""
        given = self.gives.get(name, []) if name else [node.left, node.right] if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) else []
        found = [(v, self._items(v, (*seen, name))) for v in given]
        if any(items is not None for _, items in found):
            return [x for v, items in found for x in ([v] if items is None else items)]
        return node.elts if isinstance(node, (ast.List, ast.Tuple)) else None

    def _step(self) -> None:
        self.steps += 1
        if self.steps > STEPS:
            raise TooLong

    # what an expression is worth

    def values(self, node: ast.AST | None) -> list[str]:
        """The paths, or the texts, an expression may be, each part no one can read as UNKNOWN."""
        self._step()
        read = getattr(self, f"_{type(node).__name__.lower()}", None)
        out = list(dict.fromkeys(v if len(v) < 100_000 else UNKNOWN for v in (read(node) if read else [UNKNOWN])))
        return out if len(out) <= MOST else [*out[:MOST], UNKNOWN]

    def _union(self, nodes) -> list[str]:
        return [v for n in nodes if n is not None for v in self.values(n)]

    def _product(self, make, nodes) -> list[str]:
        return [make(x) for x in itertools.islice(itertools.product(*map(self.values, nodes)), MOST + 1)]

    @staticmethod
    def _path(parts: tuple[str, ...]) -> str:
        """The path some parts make, joined: an absolute one starts it anew."""
        out = parts[0] if parts else "."
        for part in parts[1:]:
            out = part if re.match(r"[\\/~]|[A-Za-z]:|\$(?:BRAIN_)?HOME", part) else f"{out}/{part}"
        return out

    def _constant(self, node) -> list[str]:
        return [str(node.value)]

    def _joinedstr(self, node) -> list[str]:
        return self._product("".join, node.values)

    def _binop(self, node) -> list[str]:
        if isinstance(node.op, ast.Div):
            return self._product(self._path, (node.left, node.right))
        if isinstance(node.op, ast.Mod):   # 'rm %s' % p
            return self._filled(node.left)
        return self._product("".join, (node.left, node.right))

    def _filled(self, node) -> list[str]:
        return [re.sub(r"%[-\d.]*\w|\{\w*\}", UNKNOWN, v) for v in self.values(node)]

    def _list(self, node) -> list[str]:
        return self._union(node.elts)

    def _dict(self, node) -> list[str]:
        return self._union([*node.keys, *node.values])

    def _listcomp(self, node) -> list[str]:
        return self.values(node.elt)

    def _dictcomp(self, node) -> list[str]:
        return self._union([node.key, node.value])

    def _formattedvalue(self, node) -> list[str]:
        return self.values(node.value)

    def _ifexp(self, node) -> list[str]:
        return self._union([node.body, node.orelse])

    def _boolop(self, node) -> list[str]:
        return self._union(node.values)

    _tuple = _set = _list
    _generatorexp = _setcomp = _listcomp
    _namedexpr = _starred = _formattedvalue

    def _name(self, node) -> list[str]:
        given = self.gives.get(node.id)
        if given is None:
            return ["."] if node.id == "__file__" else [UNKNOWN]
        if node.id in self.asking:
            self.cut.add(node.id)
            return self.asking[node.id]
        if node.id not in self.known:
            over, self.cut, self.asking[node.id] = self.cut, set(), []
            for _ in range(4):   # p = p / 'x': what p is without it, then with it, then with the next one
                out = list(dict.fromkeys(self._union(given)))
                self.asking[node.id] = out if len(out) <= MOST else [*out[:MOST - 1], UNKNOWN]
                if node.id not in self.cut:
                    break
            out, asked = self.asking.pop(node.id), self.cut - {node.id}
            self.cut = over | asked
            if asked:   # read inside another name's own value: not settled yet
                return out
            self.known[node.id] = out or [UNKNOWN]
        return self.known[node.id]

    def _attribute(self, node) -> list[str]:
        if node.attr == "parent":
            return [os.path.dirname(v.rstrip("/\\")) or "." for v in self.values(node.value)]
        if self._dotted(node) == "sys.executable":
            return ["python"]
        if node.attr in ("name", "stem"):
            return self._last(node.value)
        return ["/dev/null"] if self._dotted(node) == "os.devnull" else [UNKNOWN]

    def _last(self, node) -> list[str]:
        return [NAME if UNKNOWN in v else re.split(r"[\\/]", v)[-1] or NAME for v in self.values(node)]

    def _subscript(self, node) -> list[str]:
        base = self._dotted(node.value)
        if base == "os.environ":
            return self._environ([node.slice])
        if base == "sys.argv":
            at = node.slice.value if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int) else 0
            sure = at > 0 and not any(re.search(r"[$`*?]", a) for a in self.argv[:at])   # "$@" may be several
            return (self.argv[at - 1:at] if sure else self.argv) or [UNKNOWN]
        return self.values(node.value)

    def _environ(self, args) -> list[str]:
        return [v for name in self._union(args[:1]) if (v := os.environ.get(name))] or self._union(args[1:]) or [UNKNOWN]

    def _call(self, node) -> list[str]:
        base, name = self._callee(node.func)
        held = [node.func.value] if isinstance(node.func, ast.Attribute) and not base else []
        if not base and name in self.functions or name == "join" and held and isinstance(held[0], ast.Constant):
            return [UNKNOWN]   # a function of the code's own, whatever its name; '/'.join(parts)
        if name == "format" and held:
            return self._filled(held[0])
        if name in ("get", "getenv") and base in ("os.environ", "os"):
            return self._environ(node.args)
        if name in ("brain_home", "stamp_path", "stamp_file"):   # the home itself: most machines set no BRAIN_HOME
            return [paths.brain_home().as_posix() + ("" if name == "brain_home" else "/public-check/x")]
        if name in ("home", "cwd", "getcwd"):
            return ["~" if name == "home" else "."]
        if base == "tempfile":
            return ["/tmp/x"]
        if name in _JOINS:   # join(*parts): each of them
            parts = [x for a in node.args for x in ((self._items(a.value) or [ast.Constant(UNKNOWN)]) if isinstance(a, ast.Starred) else [a])]
            return self._product(self._path, [*held, *parts]) if held or parts else ["."]
        if name in ("map", "filter", "zip", "chain"):
            return self._union(node.args[1:] if name in ("map", "filter") else node.args)
        if name == "glob" and held and node.args:
            return self._product(self._path, [*held, node.args[0]])
        if name in ("with_name", "with_suffix") and held and node.args:
            return self._product(lambda x: f"{os.path.dirname(x[0])}/{x[1]}" if name == "with_name" else os.path.splitext(x[0])[0] + x[1], [*held, node.args[0]])
        if name in _LISTS:   # glob.glob('x/*'): the pattern itself
            return self._union(node.args[:1]) if base == "glob" else [f"{v}/{UNKNOWN}" for v in self._union(held or node.args[:1]) or ["."]]
        if name == "dirname":
            return [os.path.dirname(v) for v in self._union(node.args[:1])]
        if name == "basename" and node.args:
            return self._last(node.args[0])
        return self._union(held or node.args[:1]) if name in _SAME else [UNKNOWN]

    # what a call is

    def _dotted(self, node: ast.AST) -> str:
        """The module, or the function, a chain of names stands for (« o.path » os.path after « import os as o »); '' for a value."""
        if isinstance(node, ast.Attribute):
            base = self._dotted(node.value)
            return f"{base}.{node.attr}" if base else ""
        return self.modules.get(node.id, "") if isinstance(node, ast.Name) else ""

    def _callee(self, func: ast.AST) -> tuple[str, str]:
        """(the module, '' for a value's method or a plain name; the name) of what is called."""
        if isinstance(func, ast.Name):
            base, _, name = self.modules.get(func.id, "").rpartition(".")
            return (base, name) if base else ("", func.id)
        return (self._dotted(func.value), func.attr) if isinstance(func, ast.Attribute) else ("", "")

    # what the code writes

    def writes(self, only: bool = False) -> str:
        """The first writing call whose target may be a proof, or is one no one can read; '' for none (``only``: a proof alone, in
        a code that names the engine's writer of a stamp and nothing else of the home)."""
        calls = [n for n in self.nodes if isinstance(n, ast.Call)]
        went = [v for n in calls if self._callee(n.func)[1] == "chdir" for v in self._union(n.args[:1])]
        near = ["", *(d for d in went if UNKNOWN in d or self.kind(d, "") != OUT)]   # a name with no « .. » is no proof from any other
        if self.engine and any(name == "stamp" or name == "stamps" and base.endswith("mergetogether") for base, name in (self._callee(n.func) for n in calls)):
            return "the engine's writer of a stamp"
        for node in calls:
            base, name = self._callee(node.func)
            if base in ("os", "subprocess") and _COMMANDS.fullmatch(name):
                if what := self._spawns(node):
                    return what
                continue
            targets, takes = self._targets(node, base, name)
            made = "/x.d" if name in ("mkdir", "makedirs") else ""   # a folder: what it would hold
            for value in (v + made for t in targets for v in self.values(t) or [UNKNOWN]):
                value = f"./{value}" if value.startswith(NAME) else value   # in cache/, a name may be a proof's
                folders = ("",) if re.match(r"[\\/~$]|[A-Za-z]:", value) else ["", *went] if ".." in value else near
                kind = UNREAD if value.startswith(UNKNOWN) else max(self.kind(value, d) for d in folders)
                if kind >= (PROOF if only else UNREAD) or kind == HOLDER and takes:
                    return f"{name} of {value.replace(UNKNOWN, '...')[:80]}"
        return ""

    def _targets(self, node: ast.Call, base: str, name: str) -> tuple[list[ast.AST], bool]:
        """(the expressions of what a call writes, whether it takes a folder whole): none for a call that writes nothing."""
        args, named = node.args, {k.arg: k.value for k in node.keywords}
        given = [*args, *(named[k] for k in ("path", "file", "src", "dst", "target") if k in named)]
        held = [node.func.value] if isinstance(node.func, ast.Attribute) and not base else []
        if name == "open" and base != "os":
            mode = named.get("mode") or next(iter(args[0 if held else 1:]), None)
            writes = mode is not None and any(_MODE.fullmatch(v) or UNKNOWN in v for v in self.values(mode))
            return (held or given[:1] or [node]) if writes else [], False
        if base in ("os", "shutil") and name in _CALLS:
            at, takes = _CALLS[name]
            return given[at] or [node], takes
        if held and name in _METHODS and (name not in ("rename", "replace") or len(given) == 1 and not isinstance(given[0], ast.Starred)):   # a text's takes two
            return [*held, *(given if _METHODS[name] else [])], _METHODS[name]
        return (given[:1], False) if base and _FUNCTIONS.fullmatch(name) else ([], False)

    def _spawns(self, node: ast.Call) -> str:
        """What a command the code runs does, read as the shell's: a list's words, or a text; in the folder it names."""
        given = node.args[:1] or [k.value for k in node.keywords if k.arg == "args"]
        items = self._items(given[0]) if given else []
        texts = self._union(given) if items is None else [" ".join(map(self._word, items))]
        folder = next((self._word(k.value) for k in node.keywords if k.arg == "cwd"), "")
        return next((what for t in texts if (what := self.command(f"cd {folder} && {t}" if folder else t))), "")

    def _word(self, node: ast.AST) -> str:
        """An argument as a shell's word: what a list gives runs in no shell, so its `...` is text."""
        return " ".join(v if re.fullmatch(r"[\w./:$~=-]+", v) else "'" + v.replace("'", "'\\''") + "'" for v in self.values(node))


# --- the other languages, by their writers' names: node, perl, ruby, php --------------------------------------------------------

_NAMED = re.compile(r"\b(?:(?:write|append|copy)File|createWriteStream|file_put_contents|write_text|write_bytes)|\b(?:open|fopen|unlink|rename|remove|rmtree|rmdir|rm|"
                    r"cp|mv|mkdir|touch|truncate|symlink|copy|move|exec\w*|spawn|system|shell_exec|passthru|subprocess|qx)(?:Sync)?\s*(?=[(\"'$])|"
                    r"\bFile\.(?:write|delete)|\bopen\b[^;\n]*['\"]\s*(?:>|\+?[wa][b+]*['\"])")

# Python that does not parse: its own calls too
_CALLED = re.compile(r"\b(?:os|shutil|subprocess)\.(?:" + "|".join(sorted({*_CALLS, "run", "call"})) + r")\b|\b(?:copyfile|copy2|copytree|makedirs|"
                     r"write_(?:atomic|json)|Popen|check_\w+)\s*\(")


# --- the entry -----------------------------------------------------------------------------------------------------------------

def writes(lang: str, code: str, argv: list[str], kind, command, only: bool = False) -> str:
    """The writing call of ``code`` that may reach a proof, '' for none (see Python for ``kind``, ``command`` and ``only``)."""
    if lang == "python":
        try:
            return Python(code, argv, kind, command).writes(only)
        except TooLong:
            return "a code too long to follow"
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            pass   # a template, another Python's syntax: by name
    named = lang == "python" and re.search(r"\bstamps?(?:_path|_file)?\s*\(", code) if only else _NAMED.search(code) or lang == "python" and _CALLED.search(code)
    return named[0][:40] if named else ""


def concerns(code: str, argv: list[str], kind) -> bool:
    """Whether code has to do with a proof or a folder that holds one: its text names the home so, a path it spells or one it
    is given is one."""
    if stamppaths.concerns(code) or any(kind(a, "") >= HOLDER for a in argv):
        return True
    texts = {x[2] for x in g.LITERAL.finditer(code) if re.search(r"[\\/]", x[2]) and len(x[2]) < 300}
    words = {w for x in texts if ".." in x for w in re.split(r"[\s;&|<>()'\"`]+", x) if ".." in w}   # os.system('rm ../cache/never.json') run in handover/
    return any(kind(x, "") >= HOLDER for x in texts | words)
