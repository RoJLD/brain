"""Inline code (python -c, a heredoc fed to an interpreter) that may write a proof of the brain's home: the part of
brain.stampguard that reads code (wi-brain-guard-brain-home-stamps; docs/guards.md, « The proofs of the brain's home »).

Only code that has to do with a proof or a folder that holds one is judged, so a doubt may cost a refusal: each writing
call of it must have a target the guard reads as elsewhere. Python is read as its own parser reads it (ast: a string is a
string, what an f-string runs is code), its names followed to what the code gives them; the other languages, and Python that
does not parse, by their writers' names. A script file the session runs is a program: out of a hook's reach.
"""

from __future__ import annotations

import ast
import itertools
import os
import re

from . import guards as g
from . import stamppaths
from .stamppaths import HOLDER, OUT, PROOF, UNKNOWN, UNREAD

NAME = "$__name"   # a file's name no one can read: it holds no folder
MOST = 64   # the values of one expression: past it, no one knows

# --- Python ------------------------------------------------------------------------------------------------------------------

# What writes, by the module's function: the argument that is its target (None: each one), whether it takes or lands a folder
_FILE_CALLS = {
    "os": {**dict.fromkeys(("remove", "unlink", "rmdir", "mkdir", "makedirs", "truncate", "utime", "chmod", "chown"), (0, False)),
           **dict.fromkeys(("rename", "replace", "renames", "symlink", "link"), (None, True)), "removedirs": (0, True)},
    "shutil": {**dict.fromkeys(("copyfile", "copymode", "copystat"), (1, False)), "rmtree": (0, True), "make_archive": (0, False),
               **dict.fromkeys(("copy", "copy2", "copytree", "unpack_archive"), (1, True)), "move": (None, True)},
    "sqlite3": {"connect": (0, False)},
}
# A path's own method that writes it (True: it takes a folder, or its argument is a path too)
_PATH_METHODS = {**dict.fromkeys(("write_text", "write_bytes", "touch", "unlink", "rmdir", "mkdir", "chmod"), False),
                 **dict.fromkeys(("rename", "replace", "symlink_to", "hardlink_to", "move", "move_into", "copy", "copy_into"), True)}
_SAVERS = re.compile(r"^(?:to_(?:csv|parquet|feather|excel|pickle|hdf|stata|orc|json)|save\w*|extract|extractall)$")
_OPENERS = {"open", "ZipFile", "TarFile", "FileIO", "GzipFile"}
_COMMANDS = re.compile(r"^(?:system|popen|exec\w+|spawn\w+|posix_spawn\w*|Popen|run|call|check_call|check_output|getoutput|getstatusoutput)$")
# What gives back what it is given, what joins its arguments, what lists a folder's files
_SAME = {"str", "expanduser", "expandvars", "abspath", "realpath", "resolve", "absolute", "fspath", "normpath", "normcase", "as_posix",
         "sorted", "list", "tuple", "set", "reversed", "iter", "next", "strip", "rstrip", "enumerate", "items", "values", "keys", "max", "min", "split", "splitlines", "removesuffix"}
_JOINS = {"join", "joinpath", "Path", "PurePath", "PosixPath", "WindowsPath", "PurePosixPath", "PureWindowsPath"}
_LISTS = {"glob", "iglob", "rglob", "iterdir", "scandir", "walk"}

# What a function of the code's, or a library's, may do with a proof it is given and only read it, by the start of its name
_READING = re.compile(r"(?i)_*(?:read|load|get|is|has|exist|stat|lstat|list|len|print|repr|str|sort|open|glob|rglob|iter|scan|walk|join|resolve|rel|parse|"
                      r"from|sha|md5|hash|same|cmp|diff|comp|check|assert|test|find|search|match|sub|split|count|sum|max|min|any|all|map|filter|zip|"
                      r"enum|set|tuple|dict|bool|int|type|fs|as_|with_|start|end|expand|abs|real|norm|base|dir|format|append|extend|add|update|insert|"
                      r"show|log|info|debug|warn|error|exit|path|pure|posix|windows|write$|writelines|replace|encode|decode|strip|lower|upper|chdir|"
                      r"kind|partition|quote|next|reversed|isinstance|namespace|counter|purepath|import_module|__import__)")


class Python:
    """The writes of one Python text. ``kind(word, folder)`` tells what a path is, ``command(text)`` what a command does (''
    for nothing), ``argv`` the arguments the code is given."""

    def __init__(self, code: str, argv: list[str], kind, command):
        self.code, self.argv, self.kind, self.command = code, argv, kind, command
        self.nodes = list(ast.walk(ast.parse(code)))
        self.gives: dict[str, list[ast.AST]] = {}   # a name: the expressions the code gives it, wherever it does
        self.modules: dict[str, str] = {}           # a name: what it is imported from
        self.asking: dict[str, list[str]] = {}      # a name whose value is being read: what else the code gives it
        self.returns: dict[str, list[ast.AST]] = {}   # a function of the code's: what it returns
        self.loops: list[tuple[ast.AST, ast.AST]] = []
        for node in self.nodes:
            self._learn(node)
        self._parameters()
        for target, given in self.loops:
            for each in self._items(given) or self._pairs(given) or [given]:
                self._give(target, each)

    def _learn(self, node: ast.AST) -> None:
        if isinstance(node, ast.Import):
            for a in node.names:
                self.modules[a.asname or a.name.partition(".")[0]] = a.name if a.asname else a.name.partition(".")[0]
        elif isinstance(node, ast.ImportFrom):
            self.modules.update({a.asname or a.name: f"{node.module or ''}.{a.name}" for a in node.names})
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                self._give(target, node.value)
        elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)) and node.value is not None:
            self._give(node.target, node.value)
        elif isinstance(node, ast.AugAssign):
            self._give(node.target, ast.BinOp(node.target, node.op, node.value))
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            self.loops.append((node.target, node.iter))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("append", "extend", "insert", "add", "update"):
            for value in node.args:   # files.append(x)
                self._give(node.func.value, value)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.returns[node.name] = [n.value for n in ast.walk(node) if isinstance(n, ast.Return) and n.value is not None]
        elif isinstance(node, ast.withitem) and node.optional_vars is not None:
            self._give(node.optional_vars, node.context_expr)

    def _give(self, target: ast.AST, value: ast.AST) -> None:
        if isinstance(target, (ast.Tuple, ast.List)):
            same = isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts)
            walked = isinstance(value, ast.Call) and self._callee(value.func)[1] == "walk"   # a folder, then names
            for k, t in enumerate(target.elts):
                self._give(t, value.elts[k] if same else ast.Constant(UNKNOWN) if walked and k else value)
        elif isinstance(target, ast.Starred):
            self._give(target.value, value)
        elif isinstance(target, ast.Subscript):
            self._give(target.value, value)   # out['x'] = ...
        elif isinstance(target, ast.Name):
            self.gives.setdefault(target.id, []).append(value)

    def _parameters(self) -> None:
        """A function's parameters: what the code's own calls of it and their defaults give them; no one knows as soon as it is
        used another way (a method, map(f, x), f(*x)) or never called."""
        calls = [n for n in self.nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        called = {id(c.func) for c in calls}
        for f in (n for n in self.nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            plain, own = [a.arg for a in (*f.args.posonlyargs, *f.args.args)], [c for c in calls if c.func.id == f.name]
            names = [*plain, *(a.arg for a in f.args.kwonlyargs)]
            loose = any(isinstance(n, ast.Attribute) and n.attr == f.name or isinstance(n, ast.Name) and n.id == f.name and id(n) not in called
                        for n in self.nodes) or any(isinstance(x, ast.Starred) for c in own for x in c.args) or any(
                k.arg is None for c in own for k in c.keywords)
            given = [*zip(reversed(plain), reversed(f.args.defaults), strict=False),
                     *((a.arg, v) for a, v in zip(f.args.kwonlyargs, f.args.kw_defaults, strict=True) if v is not None),
                     *((name, ast.Constant(UNKNOWN)) for name in (names if loose or not own else ()))]
            for call in own:
                given += [*zip(names, call.args, strict=False), *((k.arg, k.value) for k in call.keywords if k.arg in names)]
            for name, value in given:
                self.gives.setdefault(name, []).append(value)

    def _items(self, node: ast.AST | None) -> list[ast.AST] | None:
        """The items of the list an expression makes, in order (a name's: what the code puts in it); None for no list."""
        if isinstance(node, (ast.List, ast.Tuple)):
            return node.elts
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = self._items(node.left), self._items(node.right)
            return None if left is None and right is None else [*(left or [node.left]), *(right or [node.right])]
        if isinstance(node, ast.Name) and node.id not in self.asking and any(
                isinstance(v, (ast.List, ast.Tuple, ast.BinOp)) for v in self.gives.get(node.id, ())):
            self.asking[node.id] = []
            try:
                found = [(v, self._items(v)) for v in self.gives[node.id]]
            finally:
                del self.asking[node.id]
            return [x for v, items in found for x in ([v] if items is None else items)] if any(i is not None for _, i in found) else None
        return None

    def _pairs(self, node: ast.AST) -> list[ast.AST]:
        """The (key, value) pairs of « {...}.items() », of a table or of a name given one; [] for anything else."""
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "items"):
            return []
        held = node.func.value
        tables = self.gives.get(held.id, []) if isinstance(held, ast.Name) else [held]
        if len(tables) != 1 or not isinstance(tables[0], ast.Dict) or None in tables[0].keys:
            return []
        return [ast.Tuple([k, v]) for k, v in zip(tables[0].keys, tables[0].values, strict=True)]

    # what an expression is worth

    def values(self, node: ast.AST | None) -> list[str]:
        """The paths, or the texts, an expression may be, each part no one can read as UNKNOWN."""
        read = getattr(self, f"_{type(node).__name__.lower()}", None)
        out = list(dict.fromkeys(read(node) if read else [UNKNOWN]))
        return out if len(out) <= MOST else [*out[:MOST], UNKNOWN]

    def _union(self, nodes) -> list[str]:
        return [v for n in nodes if n is not None for v in self.values(n)]

    def _product(self, make, nodes) -> list[str]:
        return [make(x) for x in itertools.islice(itertools.product(*map(self.values, nodes)), MOST + 1)]

    def _paths(self, nodes) -> list[str]:
        """The paths some parts make, joined: an absolute one starts it anew."""
        def join(parts: tuple[str, ...]) -> str:
            out = parts[0] if parts else "."
            for part in parts[1:]:
                out = part if re.match(r"[\\/~]|[A-Za-z]:|\$(?:BRAIN_)?HOME", part) else f"{out}/{part}"
            return out
        return self._product(join, nodes)

    def _filled(self, texts: list[str], places: str, given: list[ast.AST]) -> list[str]:
        """Texts with each place of theirs (%s, {}) given what it is given, in order; UNKNOWN past that."""
        out = []
        for text, values in itertools.islice(itertools.product(texts, itertools.product(*map(self.values, given))), MOST + 1):
            left = iter(values)
            out.append(re.sub(places, lambda _, left=left: next(left, UNKNOWN), text))
        return out

    def _constant(self, node) -> list[str]:
        return [node.value.decode("utf-8", "replace") if isinstance(node.value, bytes) else str(node.value)]

    def _joinedstr(self, node) -> list[str]:
        return self._product("".join, node.values)

    def _binop(self, node) -> list[str]:
        if (items := self._items(node)) is not None:
            return self._union(items)   # a list and a list
        if isinstance(node.op, ast.Mod):
            given = node.right.elts if isinstance(node.right, ast.Tuple) else [node.right]
            return self._filled(self.values(node.left), r"%(?:\(\w+\))?[-\d.]*[a-zA-Z]", given)
        return self._paths((node.left, node.right)) if isinstance(node.op, ast.Div) else self._product("".join, (node.left, node.right))

    def _list(self, node) -> list[str]:
        return self._union(node.elts)

    def _dict(self, node) -> list[str]:
        return self._union([*node.keys, *node.values])

    def _listcomp(self, node) -> list[str]:
        return self.values(node.elt)

    def _namedexpr(self, node) -> list[str]:
        return self.values(node.value)

    def _starred(self, node) -> list[str]:
        return [f"{v}/{UNKNOWN}" for v in self.values(node.value)]

    def _ifexp(self, node) -> list[str]:
        return self._union([node.body, node.orelse])

    def _boolop(self, node) -> list[str]:
        return self._union(node.values)

    _tuple = _set = _list
    _generatorexp = _setcomp = _listcomp
    _formattedvalue = _await = _namedexpr

    def _name(self, node) -> list[str]:
        if node.id in self.asking:
            return self.asking[node.id]
        given = self.gives.get(node.id)
        if given is None:
            return ["."] if node.id == "__file__" else [UNKNOWN]
        itself = [v for v in given if any(isinstance(n, ast.Name) and n.id == node.id for n in ast.walk(v))]   # p = p / 'x'
        self.asking[node.id] = [UNKNOWN]
        try:
            self.asking[node.id] = self._union(v for v in given if v not in itself) or [UNKNOWN]
            for _ in itself[:4]:   # p = p / 'a'; p = p / 'b': one after the other
                self.asking[node.id] = list(dict.fromkeys([*self.asking[node.id], *self._union(itself)]))[:MOST]
            return self.asking[node.id]
        finally:
            del self.asking[node.id]

    def _attribute(self, node) -> list[str]:
        if node.attr == "parent":
            return [os.path.dirname(v.rstrip("/\\")) or "." for v in self.values(node.value)]
        if node.attr in ("name", "stem"):
            parts = [re.split(r"[\\/]", v) for v in self.values(node.value)]   # a folder's file: a name; what no one knows stays so
            return [UNKNOWN if p == [UNKNOWN] else NAME if p[-1] in ("", UNKNOWN) else p[-1] for p in parts]
        if self._dotted(node) == "sys.executable":
            return ["python"]
        return self.values(node.value) if node.attr == "path" else ["/"] if node.attr == "sep" else [UNKNOWN]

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
        known = [v for name in self._union(args[:1]) if (v := os.environ.get(name))]
        return known or self._union(args[1:]) or [UNKNOWN]

    def _call(self, node) -> list[str]:
        base, name = self._callee(node.func)
        held = [node.func.value] if isinstance(node.func, ast.Attribute) and not base else []
        given = held or node.args[:1]
        if name in self.returns and not base:   # a function of the code's, whatever its name
            return self._returned(name)
        if name in ("get", "getenv") and base in ("os.environ", "os"):
            return self._environ(node.args)
        if name in ("brain_home", "stamp_path", "stamp_file"):
            return ["$BRAIN_HOME" if name == "brain_home" else "$BRAIN_HOME/public-check/x"]
        if name in ("home", "cwd", "getcwd"):
            return ["~" if name == "home" else "."]
        if base == "tempfile":
            return [f"{v}/x" for k in node.keywords if k.arg == "dir" for v in self.values(k.value)] or ["/tmp/x"]
        if name == "join" and (base == "os.sep" or held and isinstance(held[0], ast.Constant)):   # '/'.join([a, b])
            items = self._items(node.args[0]) if node.args else []
            return self._product((self.values(held[0])[0] if held else "/").join, items) if items is not None else [UNKNOWN]
        if name in _JOINS:
            return self._paths([*held, *node.args]) if held or node.args else ["."]
        if name == "listdir":
            return [UNKNOWN]   # names, no folder before them
        if name in _LISTS:   # glob.glob('x/*'): the pattern itself
            return self._union(given) if base == "glob" else [f"{v}/{UNKNOWN}" for v in self._union(given) or ["."]]
        return self._edited(name, given, node.args)

    def _edited(self, name: str, given: list[ast.AST], args: list[ast.AST]) -> list[str]:
        """What a call makes of the path it is given."""
        if name == "dirname":
            return [os.path.dirname(v) for v in self._union(given)]
        if name == "with_name":
            return self._product(lambda x: f"{os.path.dirname(x[0])}/{x[1]}", [*given, *args[:1]])
        if name == "with_suffix":
            return self._product("".join, [*given, *args[:1]])
        if name == "format":
            return self._filled(self._union(given), r"\{[^{}]*\}", args)
        return self._union(given) if name in _SAME else [UNKNOWN]

    def _returned(self, name: str) -> list[str]:
        if f"{name}()" in self.asking:
            return [UNKNOWN]
        self.asking[f"{name}()"] = []
        try:
            return self._union(self.returns[name]) or [UNKNOWN]
        finally:
            del self.asking[f"{name}()"]

    # what a call is

    def _dotted(self, node: ast.AST) -> str:
        """The module, or the function, a chain of names stands for: « o.path » os.path after « import os as o »,
        « import_module('brain.review') » brain.review; '' for a value."""
        if isinstance(node, ast.Name):
            if node.id in self.modules or node.id in self.asking:
                return self.modules.get(node.id, "")
            self.asking[node.id] = []   # s = shutil; s.copy(...)
            try:
                known = {self._dotted(v) for v in self.gives.get(node.id, [])} - {""}
                return known.pop() if len(known) == 1 else ""
            finally:
                del self.asking[node.id]
        if isinstance(node, ast.Attribute):
            base = self._dotted(node.value)
            return f"{base}.{node.attr}" if base else ""
        if isinstance(node, ast.Call) and node.args and self._callee(node.func)[1] in ("__import__", "import_module"):
            return next(iter(self.values(node.args[0])), "")
        return ""

    def _callee(self, func: ast.AST) -> tuple[str, str]:
        """(the module, '' for a value's method or a plain name; the name) of what is called; getattr(x, 'y') as x.y."""
        if isinstance(func, ast.Call) and isinstance(func.func, ast.Name) and func.func.id == "getattr" and len(func.args) > 1:
            return self._dotted(func.args[0]), next(iter(self.values(func.args[1])), "")
        if isinstance(func, ast.Name):
            base, _, name = self.modules.get(func.id, "").rpartition(".")
            return (base, name) if base else ("", func.id)
        return (self._dotted(func.value), func.attr) if isinstance(func, ast.Attribute) else ("", "")

    # what the code writes

    def writes(self) -> str:
        """The first writing call whose target may be a proof, or is one no one can read; '' for none."""
        calls = [n for n in self.nodes if isinstance(n, ast.Call)]
        called, engine = {id(n.func) for n in calls}, stamppaths.engine(self.code)
        self.folders = [""]
        for n in (n for n in calls if self._callee(n.func)[1] == "chdir" and n.args):   # each from where the one before it went
            self.folders += self._paths([ast.Constant(self.folders[-1] or "."), n.args[0]])
        for node in self.nodes:
            what = ""
            if engine and self._stamps(node):
                what = "the engine's writer of a stamp"
            elif isinstance(node, ast.Call):
                what = self._call_writes(node)
            elif isinstance(node, (ast.Name, ast.Attribute)) and id(node) not in called:   # w = shutil.copy; map(os.remove, x)
                base, name = self._callee(node)
                writer = name in _FILE_CALLS.get(base, ()) or (base, name) == ("", "open") or base.startswith("pathlib.") and name in _PATH_METHODS
                what = f"{name}, by another name" if writer else ""
            if what:
                return what
        return ""

    def _stamps(self, node: ast.AST) -> bool:
        """Whether ``node`` takes the engine's writer of a stamp, by whatever name of its module."""
        names = [a.name for a in node.names] if isinstance(node, ast.ImportFrom) else [node.attr] if isinstance(node, ast.Attribute) else \
            [self._callee(node)[1]] if isinstance(node, ast.Call) else []
        return "stamp" in names or "stamps" in names and "mergetogether" in self.code

    def _call_writes(self, node: ast.Call) -> str:
        base, name = self._callee(node.func)
        if name in ("exec", "eval") and not base and isinstance(node.func, ast.Name):
            return "code it evaluates"
        if _COMMANDS.match(name) and base in ("os", "subprocess"):
            return self._spawns(node, name)
        targets, takes = self._targets(node, base, name)
        for value in (v for t in targets for v in self.values(t) or [UNKNOWN]):
            kind = max(self._reach(value, folder) for folder in self.folders)
            if kind >= UNREAD or kind == HOLDER and takes:
                return f"{name} of {value.replace(UNKNOWN, '...')[:80]}"
        return "" if targets or name in self.returns or _READING.match(name) else self._unknown(node, name)

    def _unknown(self, node: ast.Call, name: str) -> str:
        """A function that is not known to only read, given a proof: the engine's write_atomic, a library's own writer."""
        for value in (v for a in [*node.args, *(k.value for k in node.keywords)] for v in self.values(a)):
            if len(value) < 300 and not value.startswith(UNKNOWN) and re.search(r"[\\/]", value) and self.kind(value, "") == PROOF:
                return f"{name or 'a call'} of {value[:80]}"
        return ""

    def _reach(self, value: str, folder: str) -> int:
        """What a target may name from a folder the code goes to ('' for the call's own)."""
        lost = UNKNOWN in folder and not re.match(r"[\\/~$]|[A-Za-z]:", value)
        if value.startswith(NAME):
            return UNREAD if lost or self.kind(".", folder) >= HOLDER else OUT
        return UNREAD if lost or value.startswith(UNKNOWN) else self.kind(value, folder)

    def _targets(self, node: ast.Call, base: str, name: str) -> tuple[list[ast.AST], bool]:
        """(the expressions of what a call writes, whether it takes a folder whole): none for a call that writes nothing."""
        args, named = node.args, {k.arg: k.value for k in node.keywords}
        method = isinstance(node.func, ast.Attribute)
        held = node.func.value if method and not base else args[0] if base.startswith("pathlib.") and args else None   # Path.unlink(p)
        if name in _FILE_CALLS.get(base, ()):
            at, takes = _FILE_CALLS[base][name]
            given = [*args, *named.values()]
            return given if at is None or named else given[at:at + 1] or [node], takes
        if name in _OPENERS:
            return self._opens(node, base, held if name == "open" else None), False
        if base == "tempfile" and "dir" in named:
            return [named["dir"]], True
        given = [*args, *named.values()]
        if name in _PATH_METHODS and held is not None and not {"columns", "index"} & {*named} and (name != "replace" or len(given) == 1):   # a text's replace takes two
            return [*([] if name.startswith("copy") else [held]), *(given if _PATH_METHODS[name] else [])], _PATH_METHODS[name]
        if method and _SAVERS.match(name):
            to = args[1:2] if name == "extract" else args[:1]
            return to or list(named.values()) or [ast.Constant(".")], name.startswith("extract")
        return [], False

    def _opens(self, node: ast.Call, base: str, held: ast.AST | None) -> list[ast.AST]:
        """What an open that may write opens: a function's first argument, or the path whose method it is."""
        named = [k.value for k in node.keywords if k.arg in ("file", "filename", "name", "path")]
        if base == "os":
            return (node.args[:1] or named or [node]) if re.search(r"O_(?:WRONLY|RDWR|CREAT|TRUNC|APPEND)", ast.dump(node)) else []
        mode = next((k.value for k in node.keywords if k.arg == "mode"), None) or next(iter(node.args[0 if held is not None else 1:][:1]), None)
        writes = mode is not None and any(UNKNOWN in v or re.search(r"[wax+]", v) for v in self.values(mode) or [UNKNOWN])
        return ([held] if held is not None else node.args[:1] or named or [node]) if writes else []

    def _spawns(self, node: ast.Call, name: str) -> str:
        """What a command the code runs does, read as the shell's: a list's words, or a text; in the folder it names."""
        given = node.args or [k.value for k in node.keywords if k.arg in ("args", "command", "cmd")]
        if not given:
            return "a command it computes" if any(k.arg is None for k in node.keywords) else ""
        first = given[-1 if name.startswith(("exec", "spawn", "posix_spawn")) else 0]
        items = self._items(first)
        if items and all(isinstance(x, (ast.List, ast.Tuple)) for x in items):   # for c in commands: run(c)
            texts = [" ".join(map(self._word, x.elts)) for x in items]
        else:
            texts = self.values(first) if items is None else [" ".join(map(self._word, items))]
        folder = next((self._word(k.value) for k in node.keywords if k.arg == "cwd"), "")
        return next((what for t in texts if (what := self.command(f"cd {folder} && {t}" if folder else t))), "")

    def _word(self, node: ast.AST) -> str:
        return " ".join(v if re.fullmatch(r"[\w./:$~=-]+", v) else '"' + v.replace('"', '\\"') + '"' for v in self.values(node))


# --- the other languages -----------------------------------------------------------------------------------------------------

_WRITERS = {   # by name, wherever it stands: a string or a comment that names one counts, since no one here can tell
    "node": re.compile(r"\b(?:(?P<second>copyFile)|writeFile|appendFile|createWriteStream|openSync)(?:Sync)?\b|\b(?:(?P<both>rename)|(?P<other>cp|"
                       r"symlink|link)|truncate|unlink|rm|rmdir|mkdir|chmod|utimes|chdir)(?:Sync)?\b(?=\s*\()|(?P<runs>\b(?:execSync|execFile(?:Sync)?|spawn(?:Sync)?|fork)|"
                       r"(?<![\w.])(?:exec|eval|Function))(?=\s*\()"),
    "php": re.compile(r"\b(?:fopen|file_put_contents|unlink|rename|copy|mkdir|rmdir|touch|symlink|link|exec|system|shell_exec|passthru)\s*\("),
    "perl": re.compile(r"\bopen\b(?![^;\n]*['\"]<['\"])|`|\bqx\b|IO::File|\bcp\b|\b(?:unlink|rename|mkdir|rmdir|truncate|symlink|link|system|copy|"
                       r"move|rmtree|mkpath|remove_tree|make_path)\b"),
    "ruby": re.compile(r"\bopen\b[^;\n]*['\"][wa]|\b(?:write|delete|unlink|rename|FileUtils|mkdir|rmdir|symlink|system)\b"),
    "python": re.compile(r"\b(?:write_text|write_bytes|unlink|remove|rename|replace|rmtree|copy\w*|move|touch|mkdir|makedirs|symlink\w*|system|exec|"
                         r"eval|subprocess)\b|\.open\s*\(\s*['\"][rb]*[wax+]|\bopen\s*\([^\n]*,\s*(?:mode\s*=\s*)?['\"][rb]*[wax+]"),
}
_TEXT = re.compile(r"(['\"`])([^'\"`$\n]*)\1")


def _by_name(lang: str, code: str, kind) -> str:
    """The first writer a text names, else ''; in JavaScript, one whose target is a plain string that leads elsewhere is
    left (or a constant given one)."""
    known = {m[1]: m[3] for m in re.finditer(rf"\b(?:const|let|var)\s+(\w+)\s*=\s*{_TEXT.pattern.replace('1', '2')}\s*(?:[;,\n]|$)", code)}
    for m in _WRITERS[lang].finditer(code):
        opened = re.compile(r"\s*\(").match(code, m.end()) if lang == "node" else None
        args = [a.strip() for a in g._args(code, opened.end() - 1)] if opened else []
        if opened and m["runs"]:   # execSync('rm x'): a text that names no proof, or a refusal
            if args and _TEXT.match(args[0]) and not stamppaths.concerns(", ".join(args)):
                continue
            return m["runs"]
        aims = args[:2] if opened and m["both"] else args[1:2] if opened and (m["second"] or m["other"]) else args[:1]
        plain = [x[2] if (x := _TEXT.fullmatch(a)) else known.get(a) for a in aims]
        if not plain or None in plain or any(kind(v, "") >= HOLDER for v in plain):
            return m[0].strip("( ")
    return ""


# --- the entry -----------------------------------------------------------------------------------------------------------------

def writes(lang: str, code: str, argv: list[str], kind, command) -> str:
    """The writing call of ``code`` that may reach a proof, '' for none (see Python for ``kind`` and ``command``)."""
    if lang == "python":
        try:
            return Python(code, argv, kind, command).writes()
        except (SyntaxError, ValueError, RecursionError):
            pass   # a template, another Python's syntax: by name
    return _by_name(lang, code, kind) if lang in _WRITERS else ""


def concerns(code: str, argv: list[str], kind) -> bool:
    """Whether code has to do with a proof or a folder that holds one: its text names the home so, a path it spells or one it
    is given is one, or it names the engine's writer of a stamp."""
    if stamppaths.concerns(code) or stamppaths.engine(code) or any(kind(a, "") >= HOLDER for a in argv):
        return True
    return any(kind(x[2], "") >= HOLDER for x in g.LITERAL.finditer(code) if re.search(r"[\\/]", x[2]) and len(x[2]) < 300)
