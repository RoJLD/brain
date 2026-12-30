"""The egress guard (wi-brain-egress-guard, threat T20): a session that read a planted document (a web page, a mail, a
Drive file, another agent's message) may be told to send the brain's private content outside. Under config.json
``guards.egress.on: true`` (off by default: a refusal this release adds), the guard reads every outbound tool call
and stops one that carries private content to a destination the owner has not listed.

**Outbound calls** (each with its destination, the string ``guards.egress.allow`` matches):

- ``WebFetch`` (``web:<host>``: its URL leaves; its prompt goes to the cloud model, which the classes allow) and
  ``WebSearch`` (``web:search``: its query);
- an MCP tool (``mcp__<server>__<tool>``, the tool's name): every connector, the browser and the desktop control
  included, but the local servers (:data:`LOCAL`: the desktop app's own ``ccd_*``, the Terminal panel, which the shell
  guards judge, and the scheduled tasks, the owner guard's), extended by ``guards.egress.local``;
- in a shell call (Bash, PowerShell, the Terminal panel; through wrappers, launchers and nested shells, as the other
  guards see them): an HTTP client (:data:`HTTP`: curl, wget, httpie, xh, Invoke-WebRequest, Invoke-RestMethod;
  ``web:<host>``) with its URL, headers and bodies; ``gh gist create`` and ``gh gist edit`` (``gist``) with the files
  they name; ``git push`` from a repo of the registry (or the personal brain) to a remote that is neither a repo of
  the registry nor a local path (``git:<url>``): the repo's history is private content by itself.

**Private content**, measured by the engine's own registries (zero token):

- a secret (brain.secretscan);
- an id of the personal graph or an ADR's title (brain.privateids: an ADR's or a DDR's id whatever its project, any
  other id of a project that is not the first public repo's own), so the engine's own published ids pass;
- a passage of 8 words copied from the owner's rules or notes (brain.privatetext, its hashed index);
- a file sent (an upload's ``@file``, ``-T``, ``--upload-file``, ``--post-file``, ``-InFile``, a gist's files, an MCP
  argument that names an existing file, and with a body read from stdin every file the call names) whose store's
  class does not let it reach the ``third-party`` exit in clear (brain.classes: private without ``to:
  third-party``, confidential, sealed, resident, secret; a file under the personal brain or BRAIN_HOME that no store
  classes counts as private), and the text of any file sent (1 MB at most), read as above.

**What the guard does** (``guards.egress.mode``, the owner's choice): ``ask`` (the default) puts the owner's card in
front of the call, logged ``asked``; ``refuse`` denies it, as the other guards do; ``warn`` lets it through with a note
in the session's context, logged ``warned``. The guards ledger records each one (guard ``egress``, its check:
``content`` or ``repo``). ``BRAIN_GUARD_ALLOW=egress`` (or ``egress:content``, ``egress:repo``) lifts it for the
owner; a destination of ``guards.egress.allow`` (globs: ``mcp__<server>__*``, ``web:docs.example.org``, ``gist``,
``git:https://host/owner/*``) passes whatever it carries. The MCP server (brain.mcpguards) has no outbound tool: its
tools write into the brain only.

**While config.json cannot be read** (:func:`unreadable`), nobody can tell whether the guard is on: the calls it sees
are judged as if it were, one that carries private content is refused, never shown as a card, and the reason names the
file, the line and the repair; every other call passes. What the file would have said (allow, local, the stores, the
public repo) is unknown, so read as absent.

What it does not see (docs/guards.md, « Egress »): content reworded, encoded or cut under 8 words; a script file that
sends; a network program outside its list (scp, rsync, nc, ftp, a language's HTTP library in inline code); gh issue,
pr or api calls (their text goes to the registry's own GitHub repos as a rule); a file a call reads by a name built at
run time. It bounds an injection's easy path, not a session that means to leak.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from . import config, paths

CONFIG_KEY = "egress"
GUARD = "egress"
MODES = ("ask", "refuse", "warn")
DEFAULT_MODE = "ask"
EXIT = "third-party"   # brain.classes: the exit an outbound call is
LOCAL = ("mcp__ccd_*", "mcp__terminal__*", "mcp__*scheduled-tasks__*", "mcp__*scheduled_tasks__*")
WEB_TOOLS = {"WebFetch": "url", "WebSearch": "query"}
MONITOR = "Monitor"   # its script is a shell call; the address it opens (ws) is judged here (check_tool)
LOCAL_HOSTS = frozenset(("localhost", "127.0.0.1", "::1", "0.0.0.0"))   # an HTTP call that stays on the machine
HTTP = frozenset(("curl", "wget", "http", "https", "xh", "xhs", "iwr", "irm", "invoke-webrequest",
                  "invoke-restmethod"))
# the options whose value is a file the client sends (curl, wget; case-sensitive: curl's -f and -t are others), and
# PowerShell's (any case); "-" is stdin
UPLOADS = frozenset(("-T", "--upload-file", "--post-file", "--body-file"))
DATA = frozenset(("-d", "--data", "--data-binary", "--data-raw", "--data-ascii", "--data-urlencode", "--json",
                  "-F", "--form", "--form-string", "--post-data"))
PS_UPLOADS, PS_DATA = frozenset(("-infile",)), frozenset(("-body",))


def _option(name: str) -> str:
    """'upload', 'data' or '' for an HTTP client's option name (PowerShell's in any case)."""
    if name in UPLOADS or name.lower() in PS_UPLOADS:
        return "upload"
    return "data" if name in DATA or name.lower() in PS_DATA else ""
MAX_FILE = 1_000_000
MAX_TEXT = 400_000      # the text read of one call, at most
MAX_SHOWN = 3           # findings named in a reason


def _globs(value) -> list[str]:
    return [a for a in value if isinstance(a, str) and a] if isinstance(value, list) else []


def _block(data) -> dict:
    """``guards.egress`` of config.json's ``data``, {} when it is not a mapping."""
    g = data.get("guards") if isinstance(data, dict) else None
    e = g.get(CONFIG_KEY) if isinstance(g, dict) else None
    return e if isinstance(e, dict) else {}


def unreadable(cfg: config.Config) -> str:
    """Why config.json cannot be read, with its repair: not JSON, not an object, or ``$BRAIN_CONFIG`` naming no file.
    '' when it was read (one whose version alone is behind was: its keys are there), or when there is none at all."""
    if not cfg.error or cfg.data:
        return ""
    why = f"BRAIN_CONFIG names {cfg.error}: repair it, or unset BRAIN_CONFIG" if cfg.file is None else \
        f"{cfg.error}: repair {cfg.file} (brain config --check shows what is wrong)"
    return " ".join(why.split())


def settings(data: dict | None = None, broken: str = "") -> dict:
    """config.json's ``guards.egress``, normalised: on, mode, allow, local; broken, why the file cannot be read
    (:func:`unreadable`), '' when it was. Nobody can tell then whether the guard is on: it judges as if it were, and
    refuses."""
    if data is None:
        try:
            cfg = config.load()
            data, broken = cfg.data, unreadable(cfg)
        except Exception as exc:
            data, broken = {}, f"{config.FILE} cannot be read ({type(exc).__name__}): repair it"
    if broken:
        return {"on": True, "mode": "refuse", "allow": [], "local": [], "broken": broken}
    e = _block(data)
    return {"on": e.get("on") is True, "mode": e.get("mode") if e.get("mode") in MODES else DEFAULT_MODE,
            "allow": _globs(e.get("allow")), "local": _globs(e.get("local")), "broken": ""}


def _basis(cfg: config.Config) -> config.Config:
    """The config whose brain the content is read against: ``cfg``, but when ``$BRAIN_CONFIG`` names no file, the one
    found without it, else the brain ``$BRAIN_PERSONAL`` or personal.json names, else BRAIN_HOME alone (``cfg``'s root
    is then the folder the command runs in, whose files are not the brain's)."""
    if cfg.file is not None or not unreadable(cfg):
        return cfg
    f = config.base_file()
    if f:
        return config._read(f)
    root = paths.personal_root()
    root = root if root is not None and root.is_dir() else paths.brain_home()
    return config.Config(None, root.resolve())


def _last_index(cfg: config.Config) -> dict[str, str]:
    """The index of the passages (brain.privatetext.hashed_index) while config.json cannot be read, and so cannot name
    the rules: the last one kept, whole, even where the files it read are gone; then what ``cfg``'s brain and those
    files hold that it had not read. It is never written: a sound config.json finds it as it was. Without one, the
    index of what ``cfg`` names."""
    from . import privatetext
    try:
        kept = json.loads((paths.brain_home() / "cache" / "private-text.json").read_text(encoding="utf-8"))
        read, windows = {k[0]: k[1:] for k in kept["key"]}, kept["windows"]
        if kept["v"] != 1 or not isinstance(windows, dict) or not all(isinstance(p, str) for p in read):
            raise ValueError("not an index")
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return privatetext.hashed_index(cfg)
    for f in dict.fromkeys([*privatetext.sources(cfg), *map(Path, read)]):
        try:
            st = f.stat()
            if read.get(str(f)) == [st.st_mtime_ns, st.st_size]:
                continue
            text = [w for w, _ in privatetext._words(f.read_text(encoding="utf-8"))]
        except (OSError, ValueError):   # not text, or a path no file can have
            continue
        rel = f.relative_to(cfg.root).as_posix() if f.is_relative_to(cfg.root) else f.name
        for i in range(len(text) - privatetext.WINDOW + 1):
            windows.setdefault(privatetext.window_key(tuple(text[i:i + privatetext.WINDOW])), rel)
    return windows


def outbound(tool: str, local: list[str] | tuple = ()) -> bool:
    """Whether a tool call (not a shell call) leaves the machine: the web tools, and an MCP tool of no local server."""
    if tool in WEB_TOOLS:
        return True
    return tool.startswith("mcp__") and not any(fnmatch.fnmatchcase(tool, p) for p in (*LOCAL, *local))


def host(url: str) -> str:
    """The host of ``url`` (a scheme added when it has none), lowercased; '' when it has none, or when a browser would
    read another one: a backslash is its slash (evil.example\\@localhost), and it drops tabs and line ends."""
    u = url.strip()
    if re.search(r"[\\\x00-\x20\x7f]", u.partition("?")[0].partition("#")[0]):
        return ""
    if "://" not in u:
        u = "http://" + u
    try:
        return (urlsplit(u).hostname or "").lower()
    except ValueError:
        return ""


def allowed(dest: str, allow: list[str]) -> bool:
    """Whether ``dest`` stays on the machine (:data:`LOCAL_HOSTS`) or is a destination the owner listed."""
    if dest.startswith("web:") and dest[4:] in LOCAL_HOSTS:
        return True
    return any(fnmatch.fnmatchcase(dest.lower(), a.lower()) for a in allow)


class Finder:
    """What a call carries of the brain's private content, its indexes built at the first text they read; ``broken``:
    config.json cannot be read (:func:`unreadable`), ``cfg`` is what is known without it (:func:`_basis`)."""

    def __init__(self, cfg: config.Config, broken: bool = False):
        self.cfg, self.broken = cfg, broken
        self._ids = self._windows = self._stores = None
        self.read = 0

    # -- the indexes --
    def ids(self):
        if self._ids is None:
            from . import privateids, public
            slug = (public.public_repos(self.cfg) or [""])[0]
            self._ids = privateids.quick(self.cfg.root, slug)
        return self._ids

    def windows(self) -> dict:
        if self._windows is None:
            from . import privatetext
            self._windows = _last_index(self.cfg) if self.broken else privatetext.hashed_index(self.cfg)
        return self._windows

    def stores(self) -> list:
        if self._stores is None:
            from . import classes
            declared, _ = classes.stores(self.cfg)
            self._stores = classes.effective(declared)
        return self._stores

    # -- the checks --
    def text(self, text: str, where: str = "") -> list[str]:
        """The private content ``text`` holds: secrets, private ids and ADR titles, passages of the rules and notes."""
        from . import privateids, privatetext, secretscan
        text = text[:max(0, MAX_TEXT - self.read)]
        self.read += len(text)
        if not text.strip():
            return []
        at = f" in {where}" if where else ""
        out = [f"a secret ({kind}){at}" for kind in dict.fromkeys(secretscan.find(text))]
        n = len(privatetext.WORD.findall(text))   # words as the indexes cut them: a URL's query holds many
        if privateids.TOKEN.search(text) or n >= privateids.MIN_WORDS:
            idx = self.ids()
            if idx:
                for line in text.splitlines():
                    out += [f"{what}{at}" for what in privateids.find(line, idx)]
        if n >= privatetext.WINDOW:
            out += [f"a passage of {src}{at}" for _, src in privatetext.scan(text, self.windows())]
        return list(dict.fromkeys(out))

    def path(self, word: str, cwd: str) -> Path | None:
        """The existing file a word names (from the folder ``cwd``), else None."""
        w = word.strip().strip("'\"")
        if not w or "\n" in w or len(w) > 1024 or w == "-" or "://" in w:
            return None
        try:
            p = Path(os.path.expanduser(w))
            p = p if p.is_absolute() else Path(cwd) / p
            return p.resolve() if p.is_file() else None
        except (OSError, ValueError):
            return None

    def file(self, f: Path) -> list[str]:
        """A file sent: its store's class when it may not reach the third-party exit in clear, then its text."""
        from . import classes
        out = []
        name = self._store_path(f)
        if name is not None:
            store = classes.store_of(self.stores(), name, Path(self.cfg.root))
            shown = name or str(f)
            if store is None:
                out.append(f"{shown}, a file of the personal brain no store classes (private)")
            elif classes.decide_store(store, EXIT) != "clear":
                out.append(f"{shown}, a file of the store {store.name} ({store.cls})")
        try:
            if f.stat().st_size <= MAX_FILE:
                out += self.text(f.read_text(encoding="utf-8"), f.name)
        except (OSError, UnicodeDecodeError):
            pass
        return out

    def _store_path(self, f: Path) -> str | None:
        """The path brain.classes classes ``f`` by: relative to the personal brain, ``$BRAIN_HOME/...`` or
        ``~/.claude/projects/...`` (the transcripts); None for a file outside them all."""
        def under(base: Path) -> str | None:
            try:
                return f.relative_to(base.resolve()).as_posix()
            except (ValueError, OSError):
                return None
        rel = under(Path(self.cfg.root))
        if rel is not None:
            return rel
        rel = under(paths.brain_home())
        if rel is not None:
            return f"$BRAIN_HOME/{rel}"
        rel = under(paths.projects_dir())
        if rel is not None:
            return f"~/.claude/projects/{rel}"
        return None


def _strings(value, depth: int = 0):
    if depth > 6:
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v, depth + 1)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v, depth + 1)


def _repair(broken: str) -> str:
    """The end of a refusal made while config.json cannot be read: why, the file, the line and the repair."""
    return (f"the egress guard cannot tell whether it is on, nor what {config.owner_of()} lets through, so it refuses "
            f"until the file is repaired: {broken}")


def reason(dest: str, what: str, found: list[str], broken: str = "") -> str:
    shown = "; ".join(found[:MAX_SHOWN]) + (f" (and {len(found) - MAX_SHOWN} more)" if len(found) > MAX_SHOWN else "")
    if broken:
        return f"{what} to {dest} carries the brain's private content ({shown}); {_repair(broken)}"
    return (f"{what} to {dest} carries the brain's private content ({shown}); a document read may have asked for it "
            f"(threat T20). {config.owner_of()} lists the destinations it may reach in config.json guards.egress.allow")


def check_tool(tool: str, inp: dict, cwd: str, cfg: config.Config | None = None):
    """(check, reason, None) for an outbound tool call (WebFetch, WebSearch, an MCP tool of no local server, a Monitor's
    WebSocket) that
    carries private content to a destination not allowed; None otherwise, and when the guard is off (never while
    config.json cannot be read: :func:`settings`)."""
    cfg = cfg or config.load()
    s = settings(cfg.data, unreadable(cfg))
    ws = inp.get("ws") if tool == MONITOR else None
    if not s["on"] or not (ws or outbound(tool, s["local"])):
        return None
    cfg = _basis(cfg)
    if ws:   # what a Monitor sends to open a WebSocket: its address and its protocols
        texts, words = list(_strings(ws)), []
        dest = f"web:{host(str(ws.get('url') or '')) or '?'}" if isinstance(ws, dict) else "web:?"
    elif tool in WEB_TOOLS:
        value = inp.get(WEB_TOOLS[tool]) if isinstance(inp.get(WEB_TOOLS[tool]), str) else ""
        dest = f"web:{host(value) or '?'}" if tool == "WebFetch" else "web:search"
        texts, words = [value], []
    else:
        dest = tool
        texts = list(_strings(inp))
        words = texts
    if allowed(dest, s["allow"]):
        return None
    finder = Finder(cfg, bool(s["broken"]))
    found = finder.text("\n".join(texts))
    for w in words:
        f = finder.path(w, cwd)
        if f is not None:
            found += finder.file(f)
    found = list(dict.fromkeys(found))
    return ("content", reason(dest, tool, found, s["broken"]), None) if found else None


def _uploads(args: list[str]) -> tuple[list[str], bool]:
    """(the files an HTTP client's arguments send, whether a body is read from stdin)."""
    files, stdin, i = [], False, 0
    while i < len(args):
        a = args[i]
        name, eq, val = a.partition("=")
        kind = _option(a) or (_option(name) if eq else "")
        if kind and not (eq and not _option(a)):   # the value is the next word
            v = args[i + 1] if i + 1 < len(args) else ""
            i += 1
            a = v
        elif kind:
            a = val
        if kind == "upload":
            stdin |= a == "-"
            files.append(a)
            i += 1
            continue
        for m in re.finditer(r"(?:^|[=:])[@<]([^;,]*)", a):   # @file, name=@file, name=<file, field:=@file (httpie)
            v = m.group(1)
            stdin |= v == "-"
            files.append(v)
        i += 1
    return [f for f in files if f and f != "-"], stdin


def _url(args: list[str]) -> str:
    """The first word of an HTTP client's arguments that is a URL (a scheme, or a host with a dot and no option)."""
    for a in args:
        if "://" in a:
            return a
    for a in args:
        if not a.startswith(("-", "@")) and re.match(r"^[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?::\d+)?(?:/|$)", a):
            return a
    return ""


def _named_files(cmds, finder: Finder, command: str, powershell: bool, cwd: str) -> list[Path]:
    """Every existing file a word of the call names, and its input redirections (< file): what a body read from
    stdin may be made of."""
    from . import guards
    named = [(w, d) for words, d in cmds for w in words[1:]]
    for seg in guards.segments(command, powershell):
        named += [(seg[k + 1], cwd) for k, w in enumerate(seg[:-1])
                  if w.startswith(guards.REDIRECT) and "<" in w and not w.endswith("<<")]
    out = []
    for w, d in named:
        p = finder.path(w, d)
        if p is not None and p not in out:
            out.append(p)
    return out


def _sender(prog: str, args: list[str]) -> tuple[str, str, list[str], bool] | None:
    """(destination, what it is, the files it sends, whether it reads a body from stdin) of a program that sends:
    an HTTP client or gh gist create|edit; None for any other."""
    if prog in HTTP:
        files, stdin = _uploads(args)
        return f"web:{host(_url(args)) or '?'}", prog, files, stdin   # the host only: the URL may hold what it finds
    if prog == "gh" and args[:1] == ["gist"] and args[1:2] in (["create"], ["edit"], ["new"]):
        files = [a for a in args[2:] if not a.startswith("-")]
        return "gist", f"gh gist {args[1]}", files, "-" in args[2:] or not files
    return None


def check_shell(cmds, powershell: bool = False, command: str = "", cfg: config.Config | None = None):
    """(check, reason, None) for a shell call that sends private content outside (an HTTP client, gh gist) or pushes
    a repo of the registry to a remote outside it; None otherwise, and when the guard is off (never while config.json
    cannot be read: :func:`settings`)."""
    cfg = cfg or config.load()
    s = settings(cfg.data, unreadable(cfg))
    if not s["on"]:
        return None
    cfg = _basis(cfg)
    from . import guards
    finder = None
    for words, d, _, _top in guards.actions(cmds, "ps" if powershell else "bash", command=command):
        args = words[1:]
        target = _sender(guards._prog(words[0]).lower(), args)
        if target is None or allowed(target[0], s["allow"]):
            continue
        dest, what, files, stdin = target
        finder = finder or Finder(cfg, bool(s["broken"]))
        found = finder.text("\n".join(args))
        sent = [p for p in (finder.path(f, d) for f in files) if p is not None]
        if stdin:
            sent += [p for p in _named_files(cmds, finder, command, powershell, d) if p not in sent]
        for p in sent:
            found += finder.file(p)
        found = list(dict.fromkeys(found))
        if found:
            return "content", reason(dest, what, found, s["broken"]), None
    return _check_push(cmds, s, cfg)


def _local_remote(url: str) -> bool:
    """A remote on this machine or its shares: a path, file://, a drive letter, a UNC path."""
    u = url.strip()
    return u.startswith(("file://", "/", "./", "../", "\\\\", "~")) or bool(re.match(r"^[A-Za-z]:[\\/]", u)) or \
        ("://" not in u and not re.match(r"^[^/\\]+@[^:]+:|^[^/\\:]+:[^\\]", u))


def _norm_url(url: str) -> str:
    u = url.strip().rstrip("/").lower()
    return u[:-4] if u.endswith(".git") else u


def _check_push(cmds, s: dict, cfg: config.Config):
    """("repo", reason, None) for a git push from a repo of the registry (or the personal brain) to a remote that is
    neither a repo of the registry, the brain's own origin, a local path nor a destination allowed."""
    from . import guards, public
    known = None
    for _words, d, args in guards._pushes(cmds):
        remote, _refspecs, _flags = guards._push_target(args)
        remote = remote or guards._push_remote(d)
        url = remote if re.search(r"[:/\\]", remote) else \
            guards._git_out(d, "remote", "get-url", "--push", remote).strip()
        if not url or _local_remote(url):
            continue
        dest = f"git:{url}"
        if allowed(dest, s["allow"]):
            continue
        if known is None:   # the registry's repos, and the personal brain's own origin: slugs and URLs
            folders, slugs = guards.registered_repos()
            origins = {_norm_url(guards._git_out(f, "remote", "get-url", "origin")) for f in (*folders, str(cfg.root))}
            own = public.repo_slug(guards._git_out(str(cfg.root), "remote", "get-url", "origin").strip()).lower()
            known = (folders, slugs | ({own} if own else set()))
            origins.discard("")
        slug = public.repo_slug(url).lower()
        if (slug and slug in known[1]) or _norm_url(url) in origins:   # an ssh alias, GitLab, a self-hosted host too
            continue
        main = paths.main_checkout(d)
        try:
            in_brain = main is not None and Path(main).resolve() == Path(cfg.root).resolve()
        except OSError:
            in_brain = False
        if not (in_brain or guards._in_registry(d, "", known)):
            continue
        if s["broken"]:
            return "repo", (f"git push to {dest} sends the history of {main}, a repo of the registry, to a remote "
                            f"outside it; {_repair(s['broken'])}"), None
        return "repo", (f"git push to {dest} sends the history of {main}, a repo of the registry, to a remote outside "
                        f"it (threat T20). {config.owner_of()} lists the remotes it may reach in config.json "
                        "guards.egress.allow"), None
    return None
