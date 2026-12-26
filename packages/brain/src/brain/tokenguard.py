"""The machine's IPC token kept from a session's tool calls (wi-brain-ipc-token-read-guard): the owner guard refuses
``brain ipc otel-headers`` (brain.gestures), the one command that prints the token, and this module refuses the other
way to it, the file itself (brain.ipcauth.token_file: ``<BRAIN_HOME>/ipc/token``, or ``$BRAIN_IPC_TOKEN_FILE``).

Under config.json ``guards.refuse_token_read: true`` (off by default: a refusal this release adds), the owner guard
refuses, as its check ``token``:

- a ``Read`` of the token file, a ``Grep`` whose path is the token file, its folder or a folder of ``<BRAIN_HOME>``
  that holds it (unless its glob or type cannot match the file for certain: a glob the guard cannot read counts as a
  match), and a tool edit (``Edit``, ``Write``,
  ``MultiEdit``, ``NotebookEdit``) of the token file (a session never chooses the machine's token either), the tool's
  path read as Claude Code opens it (brain.guards.tool_path: trimmed, ``~``, Git Bash's ``/c/x`` on Windows, the
  working folder too). Read and Grep reach the guard through their own hook, ``tokenguard.sh``, which brain render
  registers only when the key is on (brain.render.OPTIONAL_HOOKS);
- a shell call (Bash, PowerShell, Monitor, the Terminal panel) whose words name the token file, its folder or
  ``<BRAIN_HOME>`` itself, through every path the other guards see (wrappers, launchers, nested shells, cmd /c, pwsh
  -Command): any program but the few that read only a file's name or metadata (``ls``, ``stat``, ``test``,
  ``Test-Path``, ``Get-Item``...), and those too when the call pipes or substitutes their output (``echo T | xargs
  cat``); a word given as an option's value (``-Path:x``, ``--file=x``, ``if=x``, ``@x``, ``f=@x``), in a PowerShell
  list (``'x','T'``) or joined (``Join-Path $h ipc token``, ``[IO.Path]::Combine``), an input or output redirection
  (``< T``, ``> T``), a glob that matches it, ``${NAME}`` and ``${env:NAME}``, a loopback admin share
  (``\\\\localhost\\C$\\...``) or a WSL path (``/mnt/c/...``), any spelling the file system resolves to it (``..``,
  ``~``, a link, an 8.3 name, an NTFS stream suffix);
- inline code, or a heredoc fed to an interpreter, that names the token's file as text and reads, copies or opens
  something (``python -c "open('.../ipc/token')"``, ``Path(h) / 'ipc' / 'token'``), or uses brain.ipcauth; over ssh
  any command that names it as text (the remote file cannot be resolved here).

``brain ipc ...`` is the gestures' (brain.gestures): ``brain ipc token`` reports the file and never prints it.
``BRAIN_GUARD_ALLOW=owner`` (or ``owner:token``) lifts the check for the owner. The MCP server (brain.mcpguards)
judges its effects strictly: the check is on there under the same key (off by default, as 0.5.1), and a check that
fails to judge a call refuses it; its real protection is that every answer has the token's value redacted
(brain.mcpserver), whatever the key.

What it does not see (docs/guards.md, « The machine's token »): a script file that reads the token, a path built at
run time from pieces the guard cannot read (base64, character codes, ``os.sep`` joins, a variable set by an earlier
call), a recursive read of a folder above ``<BRAIN_HOME>`` (``grep -r x ~``), a hard link, and in a shell call a link
made earlier by a script (guard.sh's prefilter reads words; tokenguard.sh's, for Read and Grep, resolves paths). The
token is readable by the owner's account, which a session shares: the guard is the lock here, and it is advisory.
"""

from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path

from . import gestures, guards, ipcauth, lazyre, paths

CONFIG_KEY = "refuse_token_read"   # config.json guards.refuse_token_read: the check is on (off by default)
CHECK = "token"
ANY, STAR = "any", "star"   # a glob's tokens beside its characters (_glob_tokens)
CLASS_REST = lazyre.compile(r"[!^]?\]?[^\]]*\]")   # a glob's class past its [: a first ] is one of its characters
READ_TOOLS = {"Read": "file_path", "Grep": "path"}
# programs that read a file's name or metadata only, never its content: they may name the token (not in a pipe)
METADATA = frozenset(("ls", "dir", "stat", "test", "[", "[[", "file", "du", "test-path", "get-item", "gi",
                      "get-childitem", "gci", "get-acl", "icacls", "cacls", "attrib", "realpath", "readlink",
                      "basename", "dirname", "cygpath", "resolve-path", "rvpa", "split-path", "echo", "printf",
                      "write-host", "write-output"))
# of those, the ones whose output is the path they name: in a pipe or a substitution it may reach a reader
PRINTERS = frozenset(("ls", "dir", "realpath", "readlink", "cygpath", "resolve-path", "rvpa", "split-path", "echo",
                      "printf", "write-output", "get-item", "gi", "get-childitem", "gci"))
# programs whose first positional word is a pattern, not a path (unless -e, -f or -Pattern gives it)
SEARCHERS = frozenset(("grep", "egrep", "fgrep", "rg", "ag", "ack", "findstr"))
# interpreters whose code words (and heredocs) are read as text for the token's path
INTERPRETER = lazyre.compile(r"^(?:python[0-9.]*w?|pythonw|py|pypy[0-9.]*|ipython[0-9.]*|node(?:js)?|deno|bun|perl|"
                             r"ruby|php|rscript|lua|osascript|jshell|groovy)$")
CODE = lazyre.compile(r"[\s();'\"]")   # an interpreter's word that is code, not a path or a name
DOTNET = lazyre.compile(r"::|\[(?:system\.)?io\.", re.I)   # a PowerShell .NET call's word: read as text too
# what code does with a path it names: a read, a copy, an open, a send (print('ipc/token') only names it)
USES = lazyre.compile(r"(?i)\b(?:open|read\w*|copy\w*|path|shutil|io|fs|file\w*|load\w*|cat|spawn\w*|exec\w*|system|"
                      r"popen|subprocess|require|get-content|send\w*|post|request\w*|urlopen|ipcauth)\b")
SEP = r"[\s'\"`,+/\\]+"   # what joins the folder's name and the file's in text: a separator, quotes, a join's comma
GLOB = lazyre.compile(r"[*?\[]")
PIPED = {"bash": lazyre.compile(r"\||\$\(|`|<\("), "ps": lazyre.compile(r"\||\$\(")}
SHARE = lazyre.compile(r"^(?:[\\/]{2}[?.][\\/]UNC|[\\/])?[\\/]([^\\/]+)[\\/]([a-z])\$(?=[\\/]|$)", re.I)
LOOPBACK = lazyre.compile(r"^(?:localhost|127(?:\.\d{1,3}){3}|\[?::1\]?|0--1\.ipv6-literal\.net|\.)$", re.I)
WSL_DRIVE = lazyre.compile(r"^/mnt/([a-z])(?=/|$)", re.I)


def enabled(data: dict | None = None) -> bool:
    """config.json's ``guards.refuse_token_read`` (off by default)."""
    if data is None:
        from . import config
        data = config.load().data
    section = data.get("guards") if isinstance(data, dict) else None
    return isinstance(section, dict) and section.get(CONFIG_KEY) is True


def token_files() -> list[Path]:
    """The token's file as brain.ipcauth reads it, and the default one when $BRAIN_IPC_TOKEN_FILE names another."""
    out = [ipcauth.token_file()]
    default = paths.brain_home() / "ipc" / "token"
    if guards._real(default) != guards._real(out[0]):
        out.append(default)
    return out


class Protected:
    """The token files, their folders and <BRAIN_HOME>, as real paths and as written (a glob is matched on both)."""

    def __init__(self):
        files = token_files()
        home = paths.brain_home()
        self.files = {guards._real(f) for f in files} | {_norm(f) for f in files}
        self.folders = {guards._real(f.parent) for f in files} | {_norm(f.parent) for f in files}
        self.home = {guards._real(home), _norm(home)}
        self.names = {(f.parent.name, f.name) for f in files}

    def kind(self, real: str) -> str:
        return "file" if real in self.files else "folder" if real in self.folders else \
            "home" if real in self.home else ""


def _norm(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def _text_pattern(prot: Protected) -> re.Pattern:
    """The token's folder and file names joined in text (``ipc/token``, ``'ipc', 'token'``, ``ipc\\token``)."""
    alts = "|".join(rf"{re.escape(d)}{SEP}{re.escape(n)}" for d, n in prot.names if d and n)
    return re.compile(rf"(?i)(?<![\w.-])(?:{alts})(?![\w.-])")


def _this_host(name: str) -> bool:
    """Whether a share's host is this machine: a loopback name or address, or its own name (COMPUTERNAME, the host
    name, its first label)."""
    if LOOPBACK.match(name):
        return True
    import socket
    mine = {os.environ.get("COMPUTERNAME", ""), socket.gethostname()}
    mine |= {m.split(".")[0] for m in mine}
    return name.lower() in {m.lower() for m in mine if m}


def _local(path: str, drive=guards.GIT_BASH_DRIVE) -> str:
    """An admin share of this machine (``\\\\localhost\\C$\\x``, ``\\\\<its name>\\C$\\x``), a WSL drive (``/mnt/c/x``)
    or, on Windows, a drive as Git Bash writes it (``/c/x``, ``/c`` for a shell: guards._drive) as the local path it
    is."""
    m = SHARE.match(path)
    if m and _this_host(m.group(1)):
        return m.group(2) + ":" + (path[m.end():] or "/")
    m = WSL_DRIVE.match(path) if os.name == "nt" else None
    return m.group(1) + ":" + (path[m.end():] or "/") if m else guards._drive(path, drive)


def _opened(raw, cwd: str) -> str:
    """A tool's path as Claude Code opens it (guards.tool_path: trimmed, ``~``, ``/c/x`` and the working folder read
    alike), an admin share or a WSL drive as its local path; '' for no path."""
    return guards.tool_path(_local(guards.TOOL_TRIM.sub("", raw), guards.TOOL_DRIVE) if isinstance(raw, str) else raw,
                            cwd)


def _glob_kind(pattern: str, prot: Protected) -> str:
    """'file', 'folder' or 'home' when the glob ``pattern`` (an absolute path) matches one, part by part (a * never
    crosses a separator), without reading the file system: a deep glob costs nothing."""
    parts = re.split(r"[\\/]+", os.path.normcase(pattern).rstrip("\\/"))
    for kind, group in (("file", prot.files), ("folder", prot.folders), ("home", prot.home)):
        for target in group:
            tparts = re.split(r"[\\/]+", target.rstrip("\\/"))
            if len(tparts) == len(parts) and all(fnmatch.fnmatchcase(t, p) for t, p in zip(tparts, parts)):
                return kind
    return ""


def _names(word: str, cwd: str, prot: Protected, literal: bool = False) -> str:
    """'file', 'folder' or 'home' when ``word`` (a path, an option's value, a list, a glob) resolves to the token,
    its folder or <BRAIN_HOME>; ``literal``: a tool's path, which holds no variable (``token::$DATA`` is the file's
    stream) and no glob, read as Claude Code opens it (_opened)."""
    if literal:
        target = _opened(word, cwd)
        return prot.kind(guards._real(os.path.abspath(target))) if target else ""
    for cand in _candidates(word):
        target = guards._path(cand, cwd)
        kind = prot.kind(guards._real(target)) or (_glob_kind(target, prot) if GLOB.search(cand) else "")
        if kind:
            return kind
    return ""


def _candidates(word: str) -> list[str]:
    """``word`` and what in it may be a path: an option's value (``-Path:x``, ``--file=x``, ``if=x``), a curl-style
    ``@x`` (``f=@x`` too), PowerShell's ``${x}``, a list's items (``'x','T'``) and their join (``$h,ipc,token``: a
    Combine's arguments), a backquote's text."""
    out = [word]
    m = re.match(r"^-{1,2}[\w-]+[:=](.+)$", word) or re.match(r"^\w+=(.+)$", word)
    if m:
        out.append(m.group(1))
    for w in list(out):
        if w.startswith(("@", "<")) and len(w) > 1:
            out.append(w[1:])
    m = re.match(r"^\$\{(.+)\}$", word)
    if m:
        out.append(m.group(1))
    if "," in word:
        items = [x.strip("'\" ") for x in word.split(",") if x.strip("'\" ")]
        out += items + ["/".join(items)]
    out = [w.strip("'\"`()") for w in out]
    return [_local(w) for w in out if w]


def _grep_tool(inp: dict, cwd: str, prot: Protected) -> str:
    """What a Grep call reaches of the token, else '': its path the file, its folder, or a folder of <BRAIN_HOME>
    that holds it, unless its type or glob cannot match the file."""
    raw = inp.get(READ_TOOLS["Grep"])
    where = guards._real(_opened(raw, cwd) or guards._drive(cwd, guards.TOOL_DRIVE))   # no path: the working folder
    if where in prot.files:
        return f"Grep in {raw}"
    inside = any(f.startswith(where.rstrip("\\/") + os.sep) for f in prot.files)
    in_home = any(where == h or where.startswith(h.rstrip("\\/") + os.sep) for h in prot.home)
    if not (where in prot.folders or (inside and in_home)):
        return ""
    return "" if _filtered_out(inp) else f"Grep in {raw or cwd}"


def _filtered_out(inp: dict) -> bool:
    """Whether a Grep's type or glob cannot match the token's file, for certain: a type is extensions, and the file has
    none; a glob is read by :func:`_may_match`, and one it cannot decide counts as a match."""
    globs, kind = inp.get("glob"), inp.get("type")
    if isinstance(kind, str) and kind and not any(f.suffix for f in token_files()):
        return True
    return isinstance(globs, str) and bool(globs) and not any(_may_match(globs, f) for f in token_files())


def _read_tool(tool: str, inp: dict, cwd: str, prot: Protected) -> str:
    """What a Read or Grep call reaches of the token, else ''."""
    if tool == "Grep":
        return _grep_tool(inp, cwd, prot)
    raw = inp.get(READ_TOOLS[tool])
    if isinstance(raw, str) and raw and _names(raw, cwd, prot, literal=True) == "file":
        return f"Read of {raw}"
    return ""


def _may_match(globs: str, f: Path) -> bool:
    """Whether a Grep's ``glob`` may let ripgrep read ``f``: it is read whole and as the several patterns Claude Code
    cuts it into (at spaces, at commas outside braces), and one of them that may match is enough. A negated pattern
    (``!*.md``) reads all the rest; an empty one, or a comment (``#``), filters nothing."""
    words = [globs, *globs.split()]
    parts = {p for w in words for p in (w, *_top_commas(w))}
    return any(not p.strip() or p.strip()[0] in "!#" or _pattern_hits(p, f) for p in parts)


def _top_commas(word: str) -> list[str]:
    """``word`` cut at its commas outside braces, what an ending comma leaves dropped."""
    out, depth = [""], 0
    for ch in word:
        depth += (ch == "{") - (ch == "}" and depth > 0)
        if ch == "," and not depth:
            out.append("")
        else:
            out[-1] += ch
    return [p for p in out if p]


def _pattern_hits(pattern: str, f: Path) -> bool:
    """Whether one pattern may match ``f``, by its name or the tail of its path, in any case; a pattern not decided
    here (:func:`_glob_tokens`) may."""
    path = f.as_posix().lower()
    starts = {0, *(i + 1 for i, ch in enumerate(path) if ch == "/")}
    for text in {pattern, pattern.replace("\\", "/")}:   # a \ escapes for ripgrep, or was meant for a separator
        tokens = _glob_tokens(text.strip().lower().lstrip("/"))
        if tokens is None or len(path) in _ends(tokens, path, starts):
            return True
    return False


def _glob_tokens(pattern: str) -> list | None:
    """The tokens of ripgrep's glob ``pattern``, read wider than ripgrep does: a character, ANY (``?`` and a class,
    whatever it holds), STAR (it crosses the separators, and ``**/`` may be nothing), a list of alternatives (braces).
    None when it is not decided here: a brace not opened or not closed, a class not
    closed, an escape of nothing."""
    stack: list[list[list]] = [[[]]]   # each open brace's alternatives, the pattern itself first
    i = 0
    while i < len(pattern):
        ch, i = pattern[i], i + 1
        here = stack[-1][-1]
        if ch == "\\":
            if i == len(pattern):
                return None
            here.append(pattern[i])
            i += 1
        elif ch == "[":
            m = CLASS_REST.match(pattern, i)
            if m is None:
                return None
            here.append(ANY)
            i = m.end()
        elif ch == "*":
            deep = pattern[i:i + 1] == "*"
            i += len(pattern[i:]) - len(pattern[i:].lstrip("*"))
            i += deep and pattern[i:i + 1] == "/"
            here.append(STAR)
        elif ch == "{":
            stack.append([[]])
        elif ch == "}":
            if len(stack) == 1:   # ripgrep reads this pattern in its own way
                return None
            alternatives = stack.pop()
            stack[-1][-1].append(alternatives)
        elif ch == "," and len(stack) > 1:
            stack[-1].append([])
        else:
            here.append(ANY if ch == "?" else ch)
    return stack[0][0] if len(stack) == 1 else None


def _ends(tokens: list, path: str, at: set[int]) -> set[int]:
    """Where ``tokens`` may end in ``path`` when they start at one of ``at``: no backtracking, so a glob of many
    wildcards costs nothing."""
    for t in tokens:
        if not at:
            break
        if t == STAR:
            at = set(range(min(at), len(path) + 1))
        elif t == ANY:
            at = {i + 1 for i in at if i < len(path)}
        elif isinstance(t, list):
            at = set().union(*(_ends(alt, path, at) for alt in t))
        else:
            at = {i + 1 for i in at if path[i:i + 1] == t}
    return at


def _edit_tool(tool: str, inp: dict, cwd: str, prot: Protected) -> str:
    raw = inp.get(guards.EDIT_TOOLS[tool])
    if isinstance(raw, str) and raw and _names(raw, cwd, prot, literal=True) == "file":
        return f"{tool} of {raw}"
    return ""


def _normalized(command: str, powershell: bool) -> str:
    """``command`` with ``${NAME}`` (bash) and ``${env:NAME}`` (PowerShell) written as ``$NAME`` and ``$env:NAME``:
    the guards' reader splits a brace, so the path would not be seen whole."""
    if powershell:
        return re.sub(r"\$\{env:(\w+)\}", r"$env:\1", command, flags=re.I)
    return re.sub(r"\$\{(\w+)\}", r"$\1", command)


def _code_says(text: str, pattern: re.Pattern) -> bool:
    """Whether code names the token's file and does something with a path, or uses brain.ipcauth."""
    return bool(re.search(r"\bipcauth\b", text) or (pattern.search(text) and USES.search(text)))


def _redirected_into(cmds, prot: Protected) -> str:
    """An output redirection into the file (echo x > T, : > T)."""
    for words, d in cmds:
        if words[0].startswith(guards.REDIRECT) and len(words) > 1 and _names(words[1], d, prot) == "file":
            return f"a redirection into {words[1]}"
    return ""


def _reads_stdin_code(words: list[str]) -> bool:
    """Whether an interpreter's command names no script: its code comes from stdin (python -, python foo-less)."""
    first = next((w for w in words[1:] if not w.startswith("-") or w == "-"), None)
    return first in (None, "-", "/dev/stdin")


def _printer_in_pipe(prog: str, words: list[str], d: str, prot: Protected) -> str:
    """A program that prints the path it names, in a call that pipes or substitutes its output: refused on the file or
    its folder, or on the home listed recursively (gci -Recurse ~/.brain | Get-Content); ls ~/.brain | head passes."""
    deep = any(w.lower() in ("-r", "-recurse", "--recursive", "-rec") or re.fullmatch(r"-[a-z]*R[a-z]*", w)
               for w in words[1:])
    for w in words:
        kind = _names(w, d, prot)
        if kind in ("file", "folder") or (kind == "home" and deep):
            return f"{prog} on {w} in a pipe or a substitution (the token's {kind})"
    return ""


def _join_path(words: list[str], d: str, prot: Protected) -> str:
    """Join-Path $h ipc token: judged on the path it makes, not its base alone."""
    parts = [w for w in words[1:] if not w.startswith("-")]
    kind = _names("/".join(parts), d, prot) if parts else ""
    return f"Join-Path {' '.join(parts)} (the token's {kind})" if kind in ("file", "folder") else ""


def _without_pattern(words: list[str]) -> list[str]:
    """A search's words without its pattern, which is no path: the first positional word, or -e's values (-f's value
    is a file, kept)."""
    given = [i + 1 for i, w in enumerate(words[:-1]) if w in ("-e", "--regexp")]
    given += [i for i, w in enumerate(words) if re.fullmatch(r"-e.+|--regexp=.+", w)]
    if not given and not any(w in ("-f", "--file") or w.startswith("--file=") for w in words[1:]):
        pos = next((i for i, w in enumerate(words[1:], 1) if not w.startswith("-")), None)
        given = [pos] if pos is not None else []
    return [w for i, w in enumerate(words) if i not in given]


def _as_text(words: list[str], prog: str, text: re.Pattern) -> str:
    """What the command's text says of the token: inline code that names it and uses a path, a .NET call naming it."""
    if INTERPRETER.match(prog) and any(CODE.search(w) and _code_says(w, text) for w in words[1:]):
        return f"{prog} (its code names the token's file)"
    if any(DOTNET.search(w) and text.search(w) for w in words):
        return f"{words[0]} (a .NET call names the token's file)"
    return ""


def _action(words: list[str], d: str, sh: str, prot: Protected, text: re.Pattern, piped: bool) -> str:
    """What one simple command (a wrapper's, a nested shell's) does to the token, else ''."""
    prog = guards._prog(words[0])
    if sh == "ssh":   # the remote file cannot be resolved here: its text alone
        return f"{' '.join(words)[:120]} over ssh (it names the token's file)" if any(text.search(w) for w in words) \
            else ""
    said = _as_text(words, prog, text)
    if said:
        return said
    low = [w.lower() for w in words]
    at = gestures.runs_brain(low)
    if at >= 0 and gestures._command(low, at + 1)[:1] == ["ipc"]:
        return ""   # brain ipc: the gestures' (otel-headers); brain ipc token never prints it
    if prog in METADATA:
        return _printer_in_pipe(prog, words, d, prot) if piped and prog in PRINTERS else ""
    if prog == "join-path":
        return _join_path(words, d, prot)
    for w in _without_pattern(words) if prog in SEARCHERS else words:
        kind = _names(w, d, prot)
        if kind:
            return f"{prog} on {w} (the token's {kind})"
    return ""


def _redirected_from(command: str, powershell: bool, folders: set[str], prot: Protected) -> str:
    """An input redirection from the file or its folder (< T)."""
    for seg in guards.segments(command, powershell):
        for k, w in enumerate(seg[:-1]):
            if w.startswith(guards.REDIRECT) and "<" in w and not w.endswith("<<") and \
                    any(_names(seg[k + 1], d, prot) for d in folders):
                return f"an input redirection from {seg[k + 1]}"
    return ""


def _shell(cmds, command: str, powershell: bool, cwd: str, prot: Protected) -> str:
    """What a shell call does to the token, else ''."""
    text = _text_pattern(prot)
    sub = "ps" if powershell else "bash"
    norm = _normalized(command, powershell)
    if norm != command:
        cmds = [*cmds, *guards.calls(norm, cwd, powershell)]
    piped = bool(PIPED[sub].search(command))   # a metadata program's output may reach a reader
    hit = _redirected_into(cmds, prot)
    fed = False   # an interpreter that reads its code from stdin (python -, node, cat <<X | python)
    for words, d, sh, _ in ([] if hit else guards.actions(cmds, sub, command=command)):
        fed = fed or (sh != "ssh" and bool(INTERPRETER.match(guards._prog(words[0]))) and _reads_stdin_code(words))
        hit = _action(words, d, sh, prot, text, piped)
        if hit:
            return hit
    if hit:
        return hit
    if fed and any(_code_says(body, text) for body in guards._heredocs(command)):
        return "an interpreter's heredoc (it names the token's file)"
    return _redirected_from(command, powershell, {d for _, d in cmds} or {cwd}, prot)


def check(tool: str, inp: dict, cwd: str, cmds=None, command: str = "", powershell: bool = False,
          strict: bool = False) -> str | None:
    """The owner guard's refusal of a call that reads, copies or replaces the machine's token, else None; on only
    under config.json guards.refuse_token_read (the hook's and the MCP server's alike), or ``strict`` (a caller that
    wants it on whatever the key; none of the engine's)."""
    if not (strict or enabled()):
        return None
    prot = Protected()
    if tool in READ_TOOLS:
        what = _read_tool(tool, inp, cwd, prot)
    elif tool in guards.EDIT_TOOLS:
        what = _edit_tool(tool, inp, cwd, prot)
    elif cmds:
        what = _shell(cmds, command, powershell, cwd, prot)
    else:
        what = ""
    if not what:
        return None
    from . import config
    return (f"{what} refused: it reaches the machine's IPC token ({ipcauth.token_file()}), which only Claude Code's "
            f"otelHeadersHelper and the Brain's services read; it is {config.owner_of()}'s (keys, config.json "
            f"guards.{CONFIG_KEY})")


def redact(obj, token: str | None = None):
    """A copy of ``obj`` (dicts, lists, strings) with the machine's token replaced wherever it appears (the MCP
    server's answers: brain.mcpserver)."""
    token = ipcauth.read() if token is None else token
    if not token:
        return obj
    if isinstance(obj, str):
        return obj.replace(token, "[the machine's IPC token, redacted]")
    if isinstance(obj, dict):
        return {k: redact(v, token) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v, token) for v in obj]
    return obj
