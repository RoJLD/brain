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
from .stamppaths import ENGINE, HOLDER, UNKNOWN, UNREAD, text_kind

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
                 **dict.fromkeys(("rename", "replace", "symlink_to", "hardlink_to", "move", "move_into"), True)}
_SAVERS = re.compile(r"^(?:to_(?:csv|parquet|feather|excel|pickle|hdf|stata|orc|json)|save\w*|extract|extractall)$")
_OPENERS = {"open", "ZipFile", "TarFile", "FileIO", "GzipFile"}
_COMMANDS = re.compile(r"^(?:system|popen|exec\w+|spawn\w+|posix_spawn\w*|Popen|run|call|check_call|check_output|getoutput|getstatusoutput)$")
# What gives back what it is given, what joins its arguments, what lists a folder's files
_SAME = {"str", "expanduser", "expandvars", "abspath", "realpath", "resolve", "absolute", "fspath", "normpath", "normcase", "as_posix",
         "sorted", "list", "tuple", "set", "reversed", "iter", "next", "strip", "rstrip", "enumerate", "items", "values", "keys"}
_JOINS = {"join", "joinpath", "Path", "PurePath", "PosixPath", "WindowsPath", "PurePosixPath", "PureWindowsPath"}
_LISTS = {"glob", "iglob", "rglob", "iterdir", "scandir", "walk"}


class Python:
    """The writes of one Python text. ``kind(word, folder)`` tells what a path is, ``command(text)`` what a command does (''
    for nothing), ``argv`` the arguments the code is given."""

    def __init__(self, code: str, argv: list[str], kind, command):
        self.code, self.argv, self.kind, self.command = code, argv, kind, command
        self.nodes = list(ast.walk(ast.parse(code)))
        self.gives: dict[str, list[ast.AST]] = {}   # a name: the expressions the code gives it, wherever it does
        self.modules: dict[str, str] = {}           # a name: what it is imported from
        self.asking: set[str] = set()
        for node in self.nodes:
            self._learn(node)
        self._parameters()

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
            self._give(node.target, node.iter)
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
        elif isinstance(target, ast.Name):
            self.gives.setdefault(target.id, []).append(value)

    def _parameters(self) -> None:
        """A function's parameters: what the code's own calls of it and their defaults give them, else no one knows."""
        calls = [n for n in self.nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        called = {id(c.func) for c in calls}
        for f in (n for n in self.nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            plain = [a.arg for a in (*f.args.posonlyargs, *f.args.args)]
            names = [*plain, *(a.arg for a in f.args.kwonlyargs)]
            given = [*zip(reversed(plain), reversed(f.args.defaults), strict=False),
                     *((a.arg, v) for a, v in zip(f.args.kwonlyargs, f.args.kw_defaults, strict=True) if v is not None)]
            if any(isinstance(n, ast.Name) and n.id == f.name and id(n) not in called for n in self.nodes):   # map(f, x)
                given += [(name, ast.Constant(UNKNOWN)) for name in names]
            for name, value in given:
                self.gives.setdefault(name, []).append(value)
            for call in (c for c in calls if c.func.id == f.name):
                for name, value in [*zip(names, call.args, strict=False), *((k.arg, k.value) for k in call.keywords)]:
                    if name in names:
                        self.gives.setdefault(name, []).append(value)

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

    def _constant(self, node) -> list[str]:
        return [node.value.decode("utf-8", "replace") if isinstance(node.value, bytes) else str(node.value)]

    def _joinedstr(self, node) -> list[str]:
        return self._product("".join, node.values)

    def _binop(self, node) -> list[str]:
        if isinstance(node.op, ast.Mod):
            return [re.sub(r"%(?:\(\w+\))?[-\d.]*[a-zA-Z]", UNKNOWN, v) for v in self.values(node.left)]
        return self._product("/".join if isinstance(node.op, ast.Div) else "".join, (node.left, node.right))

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
            return []   # d = d / 'x': what it is given elsewhere
        self.asking.add(node.id)
        try:
            return self._union(self.gives[node.id]) if node.id in self.gives else ["."] if node.id == "__file__" else [UNKNOWN]
        finally:
            self.asking.discard(node.id)

    def _attribute(self, node) -> list[str]:
        if node.attr == "parent":
            return [os.path.dirname(v.rstrip("/\\")) or "." for v in self.values(node.value)]
        if node.attr in ("name", "stem"):
            return [re.split(r"[\\/]", v)[-1] or UNKNOWN for v in self.values(node.value)]
        return self.values(node.value) if node.attr == "path" else ["/"] if node.attr == "sep" else [UNKNOWN]

    def _subscript(self, node) -> list[str]:
        base = self._dotted(node.value)
        if base == "os.environ":
            return self._environ([node.slice])
        return (self.argv or [UNKNOWN]) if base == "sys.argv" else self.values(node.value)

    def _environ(self, args) -> list[str]:
        return [os.environ.get(name) or UNKNOWN for name in self._union(args[:1])] + self._union(args[1:])

    def _call(self, node) -> list[str]:
        base, name = self._callee(node.func)
        held = [node.func.value] if isinstance(node.func, ast.Attribute) and not base else []
        given = held or node.args[:1]
        if name in ("get", "getenv") and base in ("os.environ", "os"):
            return self._environ(node.args)
        if name in ("brain_home", "stamp_path", "stamp_file"):
            return ["$BRAIN_HOME" if name == "brain_home" else "$BRAIN_HOME/public-check/x"]
        if name in ("home", "cwd", "getcwd"):
            return ["~" if name == "home" else "."]
        if base == "tempfile":
            return ["/tmp/x"]
        if name == "join" and (base == "os.sep" or held and isinstance(held[0], ast.Constant)):   # '/'.join([a, b])
            listed = node.args and isinstance(node.args[0], (ast.List, ast.Tuple))
            return self._product("/".join, node.args[0].elts if listed else node.args)
        if name in _JOINS:
            return self._product("/".join, [*held, *node.args]) if held or node.args else ["."]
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
            return [re.sub(r"\{[^{}]*\}", UNKNOWN, v) for v in self._union(given)]
        return self._union(given) if name in _SAME else [UNKNOWN]

    # what a call is

    def _dotted(self, node: ast.AST) -> str:
        """The module, or the function, a chain of names stands for: « o.path » os.path after « import os as o »,
        « import_module('brain.review') » brain.review; '' for a value."""
        if isinstance(node, ast.Name):
            if node.id in self.modules or node.id in self.asking:
                return self.modules.get(node.id, "")
            self.asking.add(node.id)   # s = shutil; s.copy(...)
            try:
                return next(filter(None, map(self._dotted, self.gives.get(node.id, []))), "")
            finally:
                self.asking.discard(node.id)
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
        called, engine = {id(n.func) for n in calls}, bool(ENGINE.search(self.code))
        self.folders = ["", *(v for n in calls if self._callee(n.func)[1] == "chdir" for v in self._union(n.args[:1]))]
        for node in self.nodes:
            what = ""
            if engine and self._stamps(node):
                what = "the engine's writer of a stamp"
            elif isinstance(node, ast.Call):
                what = self._call_writes(node)
            elif isinstance(node, (ast.Name, ast.Attribute)) and id(node) not in called:   # w = shutil.copy; map(os.remove, x)
                base, name = self._callee(node)
                what = f"{name}, by another name" if name in _FILE_CALLS.get(base, ()) or (base, name) == ("", "open") else ""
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
        return ""

    def _reach(self, value: str, folder: str) -> int:
        """What a target may name from a folder the code goes to ('' for the call's own)."""
        lost = UNKNOWN in folder and not re.match(r"[\\/~$]|[A-Za-z]:", value)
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
        if name in _PATH_METHODS and held is not None and (name != "replace" or len(args) == 1):   # a text's replace takes two
            return [held, *(args if _PATH_METHODS[name] else [])], _PATH_METHODS[name]
        if method and _SAVERS.match(name):
            to = args[1:2] if name == "extract" else args[:1]
            return to or list(named.values()) or [ast.Constant(".")], name.startswith("extract")
        return [], False

    def _opens(self, node: ast.Call, base: str, held: ast.AST | None) -> list[ast.AST]:
        """What an open that may write opens: a function's first argument, or the path whose method it is."""
        if base == "os":
            return node.args[:1] if re.search(r"O_(?:WRONLY|RDWR|CREAT|TRUNC|APPEND)", ast.dump(node)) else []
        mode = next((k.value for k in node.keywords if k.arg == "mode"), None) or next(iter(node.args[0 if held is not None else 1:][:1]), None)
        writes = mode is not None and any(UNKNOWN in v or re.search(r"[wax+]", v) for v in self.values(mode) or [UNKNOWN])
        named = [k.value for k in node.keywords if k.arg in ("file", "filename", "name", "path")]
        return ([held] if held is not None else node.args[:1] or named or [node]) if writes else []

    def _spawns(self, node: ast.Call, name: str) -> str:
        """What a command the code runs does, read as the shell's: a list's words, or a text; in the folder it names."""
        given = node.args or [k.value for k in node.keywords if k.arg in ("args", "command", "cmd")]
        if not given:
            return ""
        first = given[-1 if name.startswith(("exec", "spawn", "posix_spawn")) else 0]
        texts = [" ".join(map(self._word, first.elts))] if isinstance(first, (ast.List, ast.Tuple)) else self.values(first)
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
                         r"eval|subprocess)\b|\bopen\s*\([^)\n]*,\s*(?:mode\s*=\s*)?['\"][rb]*[wax+]"),
}
_TEXT = re.compile(r"(['\"`])([^'\"`$\n]*)\1")


def _by_name(lang: str, code: str, kind) -> str:
    """The first writer a text names, else ''; in JavaScript, one whose target is a plain string that leads elsewhere is
    left (or a constant given one)."""
    known = {m[1]: m[3] for m in re.finditer(rf"\b(?:const|let|var)\s+(\w+)\s*=\s*{_TEXT.pattern.replace('1', '2')}\s*(?:[;,\n]|$)", code)}
    for m in _WRITERS[lang].finditer(code):
        opened = re.compile(r"\s*\(").match(code, m.end()) if lang == "node" else None
        args = [a.strip() for a in g._args(code, opened.end() - 1)] if opened else []
        if opened and m["runs"] and args and text_kind(", ".join(args)) < HOLDER and _TEXT.match(args[0]):
            continue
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
    if text_kind(code) >= HOLDER or ENGINE.search(code) or any(kind(a, "") >= HOLDER for a in argv):
        return True
    return any(kind(x[2], "") >= HOLDER for x in g.LITERAL.finditer(code) if re.search(r"[\\/]", x[2]) and len(x[2]) < 300)
