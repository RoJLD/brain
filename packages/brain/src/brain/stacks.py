"""Stacks started by commands, not prompts (spec 2026-11-01 §11, the owner's decision under it): a declarative registry
and ``brain up / down / health``, one status line per stack, at zero token for the model.

Each project of projects.yaml may declare its stacks under ``stacks:``, inline or as a YAML file relative to the
project's root. Stack names are global: ``depends_on`` may name another project's stack (the Docker engine)::

  acme:
    root: ../demo
    stacks:
      gitnexus:
        depends_on: [docker]
        cwd: ../GitNexus                  # relative to the project's root (default: the root)
        start: [docker, compose, up, -d]  # argv; a string is split like a POSIX shell would (write Windows paths
        stop: [docker, compose, stop]     # as a list)
        health: {urls: [http://localhost:4747/api/health], cmd: [docker, info]}   # every check must pass
        open: http://localhost:4173   # the page a person opens (brain modules --entries, brain.hubentries), never
                          # probed: http://127.0.0.1, http://localhost or https://, no user or password in it
        logs: [docker, compose, logs, --tail, '30']   # where a failure's useful line is looked for
        timeout: 120      # seconds to wait for health after the start (default 120)
        detach: false     # true: the start command keeps running (a desktop app): launched, not waited for
        watch: false      # true: the SessionStart hook reports it when it is down (on demand: false)
        placement: local  # where it runs; or {run: local, data: volume|home} (data: a bundle component's, below)
        secrets: {HUB_BUS_PASSWORD: hub-bus-focus}   # VAR: an app secret (brain secrets), opened by this
                          # machine's key into the start's environment only, each opening logged; one sealed nowhere
                          # is left out and named (docs/vault.md, « The apps' secrets »)
        index: {api: 'http://127.0.0.1:4747', container: gitnexus}   # the stack brain index uses (brain.codeindex)
        class: service    # its tier (brain.tiers): class, profile, provides, requires, resources, fallback and,
        profile: recommended   # for recommended, recommend_when; brain check --all refuses a stack without them
        provides: [code graph]
        requires: [docker]
        resources: {ram_mb: 300, disk_gb: 3}
        fallback: the CodeRefs checked by the AST, and git grep
        recommend_when: [memory_gb >= 7]

``brain up`` starts the named stacks (every one without names) after their dependencies, waits for each health check
(bounded by its timeout) and prints one line per stack; a healthy stack is not touched, unless it is named with
``--force``: its start command then runs again. A Compose stack (its start command is ``docker compose ... up``) runs
its start command even when healthy, since ``docker compose up -d`` recreates only the containers whose configuration
changed: a changed compose file is applied, not left to the restart policy's old containers. ``brain down`` runs the stop
commands of the named stacks (every one without names) in reverse dependency order; a stack without a stop command,
or whose dependency is down, is left alone. ``brain health`` checks the named stacks, the watched ones without names,
every one with ``--all``, and starts nothing; a healthy Compose stack whose containers differ from the compose file
(the ``com.docker.compose.config-hash`` label of each container against ``docker compose config --hash '*'``, no
network) is reported STALE; a stack outside this machine's profile (brain.tiers: brain profile) that is not up is
reported OFF, never as a failure. Exit code 1 when a stack fails, is down or is stale, 2 for a registry error.
``brain health --json`` prints the same verdicts as one versioned document (:func:`reading`, the contract
``stack-health``; docs/formats.md, « Out: the stacks' health »), with the same exit codes.

A bundle component (``bundle: sovereign``) is a service of a Compose bundle the engine ships (brain.bundles): its
commands are ``docker compose up -d / stop / logs <its name>`` in ``<BRAIN_HOME>/stacks/<bundle>``, where ``brain bundle
apply`` renders the bundle, so it declares no cwd, start, stop or logs. Until that apply, ``brain up`` skips it and
``brain health`` reports it not applied. A bundle's name stands for its components in ``brain up / down / health``.
"""

from __future__ import annotations

import functools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

from . import graph, paths, proctree, projects

KEYS = {"depends_on", "cwd", "start", "stop", "health", "logs", "timeout", "detach", "watch", "placement", "index",
        "bundle", "secrets", "open"}
TIER_KEYS = {"class", "profile", "provides", "requires", "resources", "fallback", "recommend_when"}  # brain.tiers
PLACEMENTS = {"local"}       # where a stack runs; ssh://HOST, k8s://CONTEXT and node:NAME are planned
DATA = {"volume", "home"}    # where a bundle component's data lives: a Docker named volume, or under BRAIN_HOME
PLANNED = re.compile(r"^(ssh://|k8s://|node:|nas:)\S+$")
BUNDLE_FILE = "compose.yaml"  # what brain bundle apply renders into <BRAIN_HOME>/stacks/<bundle>
RESERVED = {"code-index"}  # brain health code-index checks the code index (brain.codeindex), not a stack
NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]*$")
USEFUL = re.compile(r"error|fail|fatal|panic|exception|refused|denied|cannot|unable", re.I)
URL_TIMEOUT, CMD_TIMEOUT, LOG_TIMEOUT = 3.0, 15.0, 15.0
# URL_TIMEOUT stays above 2 s: Windows takes about that long to refuse a local port, and only a refusal tells a
# stopped stack from one that could not be read (Untold)
NOT_RUN = (126, 127, 9009)   # a shell's exit codes for a tool it cannot run or find (9009: cmd.exe's)
HOOK_BUDGET, HOOK_URL_TIMEOUT, HOOK_CMD_TIMEOUT = 1.5, 0.5, 1.0
POLL = 1.0
READ_LIMIT = 60.0   # brain health --json: what one check may take in all, whatever it waits on
HEALTH_V = 1   # brain health --json's v (schemas/stack-health.schema.json, the contract stack-health)
STATES = ("OK", "DOWN", "STALE", "OFF")   # every state state() gives; a new one is a new HEALTH_V


class StackError(Exception):
    """A registry error: unknown stack, bad declaration, dependency cycle (exit code 2)."""


@dataclass
class Stack:
    name: str
    project: str
    start: list[str]
    health_urls: list[str] = field(default_factory=list)
    health_cmd: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    stop: list[str] = field(default_factory=list)
    logs: list[str] = field(default_factory=list)
    cwd: Path | None = None
    timeout: float = 120.0
    detach: bool = False
    watch: bool = False
    placement: str = "local"
    index: dict = field(default_factory=dict)
    tier: dict = field(default_factory=dict)   # its tier keys, checked by brain.tiers (brain check --all)
    bundle: str = ""                           # the Compose bundle it is a service of (brain.bundles)
    data: str = "volume"                       # where its data lives (placement.data): volume or home
    secrets: dict = field(default_factory=dict)   # VAR -> an app secret (brain.appsecrets), opened into its start only
    open: object = None                        # the URL a person opens, as declared (judged by brain.hubentries)


class Untold(str):
    """Why a check did not pass, when it gave no verdict on its stack: nothing was asked, or no answer came that could
    be read. Read as any reason by the text; brain health --json says it apart (``known`` false)."""


# Side effects, replaced by fakes in the tests.

def _probe_url(url: str, timeout: float) -> str:
    """'' when ``url`` answers below 400 within ``timeout``, else why not: :class:`Untold` unless it answered an HTTP
    error or refused the connection (nothing listens). No proxy: the stacks are local."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as r:
            return "" if r.status < 400 else f"HTTP {r.status}"
    except urllib.error.HTTPError as exc:
        return f"HTTP {exc.code}"
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        why = str(reason) or type(reason).__name__
        return why if _refused(exc) else Untold(why)


def _refused(exc: BaseException) -> bool:
    """Whether ``exc`` is a refused connection, as itself, its reason or what it was raised from (a redirect to
    another scheme wraps the refusal in its own words)."""
    seen: list[BaseException] = []
    todo: list = [exc]
    while todo:
        e = todo.pop()
        if not isinstance(e, BaseException) or any(e is s for s in seen):
            continue
        if isinstance(e, ConnectionRefusedError):
            return True
        seen.append(e)
        todo += [getattr(e, "reason", None), e.__cause__]
    return False


def _no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _exit_is_verdict(code: int) -> bool:
    """Whether a command's error is its own verdict: neither killed (a signal, below 0; an NTSTATUS on Windows) nor a
    shell or a wrapper that did not run its tool (:data:`NOT_RUN`)."""
    return 0 < code < 0xC0000000 and code not in NOT_RUN


def _env(extra: dict | None) -> dict | None:
    """This process's environment and ``extra``, a variable it gives as None taken out; None without ``extra``."""
    return {k: v for k, v in {**os.environ, **extra}.items() if v is not None} if extra else None


def _run(argv: list[str], cwd: Path | None, timeout: float, env: dict | None = None) -> tuple[int | None, str]:
    """(exit code, stdout and stderr) of ``argv``; exit code None when it did not finish within ``timeout``. ``env``:
    variables added to this process's environment for that command only (a stack's secrets)."""
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, stdin=subprocess.DEVNULL, creationflags=_no_window(), env=_env(env))
    except subprocess.TimeoutExpired:
        return None, ""
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _spawn(argv: list[str], cwd: Path | None, env: dict | None = None) -> None:
    """Launch ``argv`` detached from this process (a desktop app that keeps running), its output discarded; ``env``
    as in ``_run``."""
    kw: dict = {"start_new_session": True}
    if os.name == "nt":
        kw = {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
    subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, env=_env(env), **kw)


_clock = time.monotonic
_sleep = time.sleep


# The registry.

def _argv(value, where: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return shlex.split(value)
    if isinstance(value, list) and value and all(isinstance(v, (str, int, float)) for v in value):
        return [str(v) for v in value]
    raise StackError(f"{where}: a command is a list of arguments or a string")


def _stack(name: str, project: projects.Project, decl) -> Stack:
    where = f"stack {name!r} ({project.name})"
    if not NAME.match(name):
        raise StackError(f"{where}: a name is lowercase letters, digits, '.', '_' and '-'")
    if name in RESERVED:
        raise StackError(f"{where}: the name is reserved (brain health {name})")
    if not isinstance(decl, dict):
        raise StackError(f"{where}: a stack is a mapping")
    if not isinstance(decl.get("index") or {}, dict):
        raise StackError(f"{where}: index is a mapping (api, container...)")
    unknown = set(decl) - KEYS - TIER_KEYS
    if unknown:
        raise StackError(f"{where}: unknown key(s) {', '.join(sorted(unknown))} "
                         f"(known: {', '.join(sorted(KEYS | TIER_KEYS))})")
    health = decl.get("health") or {}
    if not isinstance(health, dict) or set(health) - {"urls", "cmd"}:
        raise StackError(f"{where}: health is a mapping of urls and/or cmd")
    urls = health.get("urls") or []
    urls = [urls] if isinstance(urls, str) else [str(u) for u in urls]
    bundle = str(decl.get("bundle") or "")
    if bundle:  # a service of a rendered Compose bundle: its commands are the bundle's
        own = sorted({"cwd", "start", "stop", "logs", "detach"} & set(decl))
        if own or not NAME.match(bundle):
            raise StackError(f"{where}: a bundle component takes its commands from its bundle ("
                             + (f"no {', '.join(own)})" if own else f"bad bundle name {bundle!r})"))
        compose = ["docker", "compose"]
        decl = {**decl, "start": [*compose, "up", "-d", name], "stop": [*compose, "stop", name],
                "logs": [*compose, "logs", "--tail", "30", name]}
    run, data = _placement(decl.get("placement"), where)
    s = Stack(name, project.name, _argv(decl.get("start"), f"{where} start"), urls,
              _argv(health.get("cmd"), f"{where} health.cmd"), [str(d) for d in decl.get("depends_on") or []],
              _argv(decl.get("stop"), f"{where} stop"), _argv(decl.get("logs"), f"{where} logs"),
              paths.brain_home() / "stacks" / bundle if bundle else
              Path(os.path.normpath(project.root / decl["cwd"])) if decl.get("cwd") else project.root,
              float(decl.get("timeout", 120)), bool(decl.get("detach", False)), bool(decl.get("watch", False)),
              run, dict(decl.get("index") or {}), {k: v for k, v in decl.items() if k in TIER_KEYS}, bundle, data)
    if not s.start:
        raise StackError(f"{where}: no start command")
    s.secrets = _secrets(decl.get("secrets"), where)
    s.open = decl.get("open")   # a bad page never keeps a stack from starting: brain check --all refuses it
    if not (s.health_urls or s.health_cmd):
        raise StackError(f"{where}: no health check (health.urls or health.cmd)")
    return s


def _placement(value, where: str) -> tuple[str, str]:
    """(run, data) of a placement: a string says where the stack runs, {run, data} also where its data lives."""
    if isinstance(value, dict):
        if set(value) - {"run", "data"}:
            raise StackError(f"{where}: placement is a string or a mapping of run and data")
        run, data = str(value.get("run", "local")), str(value.get("data", "volume"))
    else:
        run, data = str(value or "local"), "volume"
    for key, v, known in (("placement", run, PLACEMENTS), ("placement data", data, DATA)):
        if v not in known:
            planned = " (planned: wi-brain-stack-placement)" if PLANNED.match(v) else ""
            raise StackError(f"{where}: {key} {v!r} is not supported (only: {', '.join(sorted(known))}){planned}")
    return run, data


def applied(s: Stack) -> bool:
    """False for a bundle component whose bundle brain bundle apply has not rendered yet."""
    return not s.bundle or (s.cwd / BUNDLE_FILE).is_file()


def not_applied(s: Stack) -> str:
    return f"bundle {s.bundle} not applied (brain bundle plan {s.bundle}, then brain bundle apply {s.bundle})"


def load(root: Path | None = None, without: frozenset[str] = frozenset()) -> dict[str, Stack]:
    """Every stack of the registry's projects, in declaration order; a project whose stacks file is in a root not on
    this machine is left out (:func:`uncloned`), and so is each project of ``without`` (brain health --json and the
    personal sphere: :func:`hidden`, :func:`_aside`)."""
    out: dict[str, Stack] = {}
    for p in projects.load(root).values():
        if p.name in without:
            continue
        for name, d in _declaration(p).items():
            if str(name) in out:
                raise StackError(f"stack {name!r} is declared by {out[str(name)].project} and {p.name}")
            out[str(name)] = _stack(str(name), p, d)
    return out


def _declaration(p: projects.Project) -> dict:
    """``p``'s stacks as declared, inline or in its stacks file; {} for a file in a root not on this machine (a
    project cloned elsewhere: its stacks are not run here). :class:`StackError` when they do not load."""
    decl = p.stacks
    if isinstance(decl, str) and not _here(p.root):
        return {}
    if isinstance(decl, str):
        f = p.root / decl
        if not f.is_file():
            raise StackError(f"project {p.name}: stacks file {f} not found")
        try:
            decl = graph.load_yaml_file(f) or {}
        except graph.unreadable() as exc:
            raise StackError(f"project {p.name}: stacks file {f} does not load: "
                             f"{' '.join(str(exc).split())}") from None
    if not isinstance(decl or {}, dict):
        raise StackError(f"project {p.name}: stacks is a mapping or a file name")
    return decl or {}


def _aside(root: Path | None, without: frozenset[str], reg: dict[str, Stack]) -> dict[str, Stack]:
    """``reg`` and the stacks of ``without``'s projects, for what the text also takes from them and the document
    must not lose: the stacks they bring into this machine's profile, the dependencies they answer. Never checked,
    never given a row; each stack read alone, one that does not load (or a file that does not) giving none, said
    nowhere, and a name ``reg`` holds kept as ``reg``'s."""
    out = dict(reg)
    for p in projects.load(root).values() if without else []:
        if p.name not in without:
            continue
        try:
            decl = _declaration(p)
        except Exception:  # noqa: BLE001 - nothing of the personal sphere is said, its faults included
            continue
        for n, d in decl.items():
            if str(n) in out:
                continue
            try:
                out[str(n)] = _stack(str(n), p, d)
            except Exception:  # noqa: BLE001 - as above: one stack that does not load costs its siblings nothing
                continue
    return out


def uncloned(root: Path | None = None) -> list[str]:
    """The projects whose stacks file sits in a root this machine does not hold: :func:`load` leaves them out."""
    return [p.name for p in projects.load(root).values() if isinstance(p.stacks, str) and not _here(p.root)]


def _here(root: Path) -> bool:
    """Whether a project's root is on this machine; no for one on a share that does not answer, on every Python
    (``is_dir`` raises there before 3.14)."""
    try:
        return root.is_dir()
    except OSError:
        return False


def unreached(root: Path | None = None) -> list[str]:
    """Those of :func:`uncloned` whose root is not surely gone: it does not answer (``name: why``)."""
    return [f"{name}: {why}" for name, why in _unreached(root).items()]


def _unreached(root: Path | None = None) -> dict[str, str]:
    """:func:`unreached` as {project: why}."""
    out = {}
    for p in projects.load(root).values():
        try:
            if isinstance(p.stacks, str):
                p.root.stat()
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as exc:
            out[p.name] = f"its root does not answer ({type(exc).__name__})"
    return out


def plan(reg: dict[str, Stack], names: list[str]) -> list[Stack]:
    """``names`` (every stack when empty) and their dependencies, dependencies first."""
    unknown = [n for n in names if n not in reg]
    if unknown:
        raise StackError(f"unknown stack(s) {', '.join(unknown)} (declared: {', '.join(reg) or 'none'})")
    order: list[Stack] = []
    state: dict[str, int] = {}

    def visit(n: str, path: list[str]) -> None:
        if state.get(n) == 2:
            return
        if state.get(n) == 1:
            raise StackError(f"dependency cycle: {' -> '.join(path + [n])}")
        if n not in reg:
            raise StackError(f"stack {path[-1]!r} depends on unknown stack {n!r}")
        state[n] = 1
        for d in reg[n].depends_on:
            visit(d, path + [n])
        state[n] = 2
        order.append(reg[n])

    for n in names or list(reg):
        visit(n, [])
    return order


# Checks and commands.

def useful_line(text: str) -> str:
    """The line of a command's output worth reading: the last that looks like an error, else the last one."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    hits = [ln for ln in lines if USEFUL.search(ln)]
    line = (hits or lines or [""])[-1]
    return line if len(line) <= 200 else line[:197] + "..."


def _resolve(argv: list[str]) -> list[str] | None:
    exe = shutil.which(argv[0])
    return [exe, *argv[1:]] if exe else None


def check(s: Stack, url_timeout: float = URL_TIMEOUT, cmd_timeout: float = CMD_TIMEOUT) -> str:
    """'' when every health check of ``s`` passes, else the first failure (:class:`Untold`: no verdict)."""
    if not applied(s):
        return Untold(not_applied(s))
    for url in s.health_urls:
        why = _probe_url(url, url_timeout)
        if why:
            return type(why)(f"{url}: {why}")
    if s.health_cmd:
        argv = _resolve(s.health_cmd)
        if not argv:
            return Untold(f"{s.health_cmd[0]} not found")
        code, out = _run(argv, s.cwd, cmd_timeout)
        if code is None:
            return Untold(f"{' '.join(s.health_cmd)}: no answer in {cmd_timeout:g} s")
        if code:
            why = f"{' '.join(s.health_cmd)} exited {code}" + (f": {useful_line(out)}" if out.strip() else "")
            return why if _exit_is_verdict(code) else Untold(why)
    return ""


def _log_line(s: Stack) -> str:
    if not s.logs:
        return ""
    argv = _resolve(s.logs)
    if not argv:
        return ""
    _, out = _run(argv, s.cwd, LOG_TIMEOUT)
    line = useful_line(out)
    return f" | log: {line}" if line else ""


def _secrets(decl, where: str) -> dict:
    """A stack's ``secrets``: {VAR: an app secret's name} (brain.appsecrets), opened into its start only."""
    from . import appsecrets   # noqa: PLC0415 - brain.bundles imports this module
    if decl is None:
        return {}
    if not isinstance(decl, dict):
        raise StackError(f"{where}: secrets is a mapping VAR: secret-name")
    out = {}
    for var, name in decl.items():
        if not isinstance(var, str) or not appsecrets.ENV_NAME.match(var):
            raise StackError(f"{where}: secrets: {var!r} is not an environment variable's name")
        if not isinstance(name, str) or not appsecrets.NAME.match(name):
            raise StackError(f"{where}: secrets.{var}: {name!r} is not a secret's name (lower case, digits, - and _)")
        out[var] = name
    return out


def _open_secrets(s: Stack) -> dict:
    """The stack's secrets opened with this machine's device key, each opening logged; a secret sealed nowhere
    or that does not open is left out and named on stderr (the stack starts without it, as without its variable)."""
    if not s.secrets:
        return {}
    from . import appsecrets, config, keystore, vault   # noqa: PLC0415 - brain.bundles imports this module
    try:
        values, missing, errors = appsecrets.open_many(config.load(), list(s.secrets.values()), caller=s.name)
    except (vault.VaultError, keystore.KeystoreError, OSError) as exc:
        print(f"brain up {s.name}: its secrets did not open ({exc}); started without them", file=sys.stderr)
        return {}
    for var, name in s.secrets.items():
        if name in missing:
            print(f"brain up {s.name}: secret {name} ({var}) is sealed nowhere (brain secrets status); started "
                  "without it", file=sys.stderr)
        elif name in errors:
            print(f"brain up {s.name}: secret {name} ({var}) did not open: {errors[name]}", file=sys.stderr)
    return {var: values[name] for var, name in s.secrets.items() if name in values}


def _start(s: Stack, deadline: float) -> str:
    """Run the start command, its secrets in its environment only: '' when it ran, else why not."""
    argv = _resolve(s.start)
    if not argv:
        return f"start command not found: {s.start[0]}"
    env = _open_secrets(s)
    held = bool(env)
    env = {**env, **proctree.outlives(os.environ)}   # a stack outlives the night's lot that brings it up
    if s.detach:
        try:
            if env:
                _spawn(argv, s.cwd, env)
            else:   # no secret: the call as before
                _spawn(argv, s.cwd)
        except OSError as exc:
            return f"start failed: {exc}"
        finally:
            env = {}
        return ""
    left = max(deadline - _clock(), 1.0)
    code, out = _run(argv, s.cwd, left, env) if env else _run(argv, s.cwd, left)
    env = {}
    if code is None:
        return f"start did not finish in {s.timeout:g} s"
    if code:
        if held:   # its output may echo a secret it was given: never shown (read its own log)
            return f"start exited {code} (its output is not shown: the stack was given secrets)"
        line = useful_line(out)
        return f"start exited {code}" + (f": {line}" if line else "")
    return ""


def _compose(s: Stack) -> list[str] | None:
    """The ``docker compose`` argv with its global options (``-f``, ``-p``...) when ``s`` starts with ``docker compose
    ... up``, else None."""
    a = s.start
    if len(a) >= 3 and Path(a[0]).stem.lower() == "docker" and a[1] == "compose" and "up" in a[2:]:
        return a[:a.index("up", 2)]
    return None


def _hashes(text: str) -> dict[str, str]:
    return dict(ln.split(None, 1) for ln in text.splitlines() if len(ln.split()) == 2)


UNCOMPARED = "Compose does not say whether its containers follow the compose file"


def drift(s: Stack, cmd_timeout: float = CMD_TIMEOUT) -> str:
    """Why the containers of a Compose stack differ from its compose file, else '' (also when it is not a Compose
    stack or Compose cannot tell)."""
    return _compared(s, cmd_timeout)[0]


def _compare(s: Stack, cmd_timeout: float = CMD_TIMEOUT) -> str:
    """:func:`drift`, and :data:`UNCOMPARED` for a Compose stack whose Compose did not answer."""
    stale, untold = _compared(s, cmd_timeout)
    return UNCOMPARED if untold else stale


def _failed(what: str, code: int | None, out: str, cmd_timeout: float) -> str:
    """Why a command that did not end with 0 gave nothing to read."""
    if code is None:
        return f"{what}: no answer in {cmd_timeout:g} s"
    line = useful_line(out)
    return f"{what} exited {code}" + (f": {line}" if line else "")


def _compared(s: Stack, cmd_timeout: float = CMD_TIMEOUT) -> tuple[str, str]:
    """(:func:`drift`, why Compose could not tell): the first is '' when the containers match, when it is not a
    Compose stack and when Compose cannot tell, which the second says in its own words (brain health --json)."""
    base = _compose(s)
    if not base:
        return "", ""
    argv = _resolve(base)
    if not argv:
        return "", f"{base[0]} not found"
    code, out = _run([*argv, "config", "--hash", "*"], s.cwd, cmd_timeout)
    if code != 0:
        return "", _failed("docker compose config", code, out, cmd_timeout)
    want = _hashes(out)
    mine = [a for a in s.start[s.start.index("up", 2) + 1:] if not a.startswith("-")]
    if mine:  # a stack that names its services (a bundle component): the others are other stacks'
        want = {n: h for n, h in want.items() if n in mine}
    if not want:
        return "", "docker compose config gave no hash for its services"
    code, out = _run([*argv, "ps", "-a", "--format", '{{.Service}} {{.Label "com.docker.compose.config-hash"}}'],
                     s.cwd, cmd_timeout)
    if code != 0:
        return "", _failed("docker compose ps", code, out, cmd_timeout)
    have = _hashes(out)
    changed = sorted(n for n in want if have.get(n) != want[n])
    return (f"{', '.join(changed)} differ{'s' if len(changed) == 1 else ''} from the compose file; "
            f"brain up {s.name} applies it" if changed else ""), ""


def _secs(t0: float) -> str:
    return f"{round(_clock() - t0)} s"


def up(reg: dict[str, Stack], names: list[str], out=None, force: bool = False) -> int:
    out = out or sys.stdout
    failed: set[str] = set()
    unapplied: set[str] = set()  # skipped, a failure only when named
    for s in plan(reg, names):
        if not applied(s):
            print(f"{s.name} SKIPPED ({not_applied(s)})", file=out, flush=True)
            (failed if s.name in names else unapplied).add(s.name)
            continue
        blocked = [d for d in s.depends_on if d in failed or d in unapplied]
        if blocked:
            print(f"{s.name} SKIPPED ({', '.join(blocked)} failed)", file=out, flush=True)
            failed.add(s.name)
            continue
        healthy = not check(s)
        if healthy and not (force and s.name in names) and not _compose(s):
            print(f"{s.name} OK (already up)", file=out, flush=True)
            continue
        t0 = _clock()
        deadline = t0 + s.timeout
        why = _start(s, deadline)
        if not why:
            why = check(s)
            while why and _clock() < deadline:
                _sleep(POLL)
                why = check(s)
            if why:
                why = f"not healthy after {s.timeout:g} s: {why}{_log_line(s)}"
        if why:
            print(f"{s.name} FAILED ({_secs(t0)}): {why}", file=out, flush=True)
            failed.add(s.name)
        else:
            print(f"{s.name} OK ({_secs(t0)}{', compose file applied' if healthy and _compose(s) else ''})", file=out, flush=True)
    return 1 if failed else 0


def down(reg: dict[str, Stack], names: list[str], out=None) -> int:
    out = out or sys.stdout
    chosen = set(names or reg)
    rc = 0
    for s in reversed([s for s in plan(reg, names) if s.name in chosen]):
        if not s.stop or not applied(s):
            print(f"{s.name} left alone ({not_applied(s) if s.stop else 'no stop command'})", file=out, flush=True)
            continue
        dead = [d for d in s.depends_on if d in reg and check(reg[d])]
        if dead:
            print(f"{s.name} down ({', '.join(dead)} is down)", file=out, flush=True)
            continue
        t0 = _clock()
        argv = _resolve(s.stop)
        code, text = _run(argv, s.cwd, s.timeout) if argv else (127, f"{s.stop[0]} not found")
        if code == 0:
            print(f"{s.name} stopped ({_secs(t0)})", file=out, flush=True)
            continue
        why = f"stop did not finish in {s.timeout:g} s" if code is None else f"stop exited {code}"
        line = useful_line(text)
        print(f"{s.name} FAILED ({_secs(t0)}): {why}" + (f": {line}" if line else ""), file=out, flush=True)
        rc = 1
    return rc


def profile_off(reg: dict[str, Stack], root: Path | None = None) -> dict[str, str]:
    """{stack: why} for the stacks outside this machine's profile (brain.tiers); {} when it cannot tell."""
    from . import tiers
    return tiers.outside(root, reg)


def _chosen(reg: dict[str, Stack], names: list[str], every: bool, full: dict[str, Stack] | None = None) -> list[Stack]:
    """The stacks a health check reads: the named ones, else the watched ones, or every one. An unknown name is an
    error, and so are an unknown dependency of a named stack and a cycle, checked over ``full`` when given (brain
    health --json: :func:`_aside`, so that a dependency on the personal sphere is none). A fault the stacks of ``reg``
    hold is said in their words; one reached through the personal sphere by one fixed sentence, which tells nothing of
    the stacks it declares."""
    if names:
        if full is None or any(n not in reg for n in names):
            plan(reg, names)
        else:
            try:
                plan(full, names)
            except StackError:
                # the personal sphere's stacks as ends of the road: what fails then fails outside it
                plan({**{n: replace(s, depends_on=[]) for n, s in full.items() if n not in reg}, **reg}, names)
                raise StackError(f"{', '.join(names)}: a dependency through the personal sphere does not resolve "
                                 "(brain health, in the owner's own terminal, says which)") from None
        return [reg[n] for n in names]
    return [s for s in reg.values() if every or s.watch]


def health(reg: dict[str, Stack], names: list[str], every: bool = False, out=None, root: Path | None = None) -> int:
    out = out or sys.stdout
    chosen = _chosen(reg, names, every)
    if not chosen:
        print(f"no watched stack; brain health --all checks the {len(reg)} declared"
              + (f" ({', '.join(reg)})" if reg else ""), file=out)
        return 0
    rc = 0
    off = profile_off(reg, root)
    for s in chosen:
        st, why = state(s, off.get(s.name, ""))
        why = "" if st == "OK" else why   # an OK stack that Compose could not compare answers all the same
        print(f"{s.name} {st}: {why}" if why else f"{s.name} {st}", file=out, flush=True)
        rc = rc or _rc(st)
    return rc


def _rc(st: str) -> int:
    return 0 if st in ("OK", "OFF") else 1


def state(s: Stack, off: str = "") -> tuple[str, str]:
    """OK, DOWN, STALE (a Compose stack whose containers differ from its compose file) or OFF (not up, and outside
    this machine's profile: ``off`` says why), and why: the line brain health prints, which brain status reads too. An
    OK stack has a why when Compose could not compare it (:data:`UNCOMPARED`)."""
    st, why, more, _ = _verdict(s, off)
    return (st, UNCOMPARED) if st == "OK" and more else (st, why)


def _verdict(s: Stack, off: str = "", read=lambda f, s, lost: f(s)) -> tuple[str, str, str, bool]:
    """:func:`state`'s two, then what its line leaves out: of a stack OFF, why its check did not pass; of one OK, why
    its containers could not be compared with its compose file, in Compose's words; and whether its check gave a
    verdict (not :class:`Untold`). ``read`` calls each check: as it is, or :func:`_kept`."""
    why = read(check, s, Untold)
    if why:
        known, why = not isinstance(why, Untold), str(why)
        return ("OFF", off, why, known) if off else ("DOWN", why, "", known)
    stale, untold = read(_compared, s, lambda why: ("", why))
    return ("STALE", stale, "", True) if stale else ("OK", "", untold, True)


# brain health --json (the contract stack-health; docs/formats.md, « Out: the stacks' health »).

def _kept(f, s: Stack, lost):
    """``f(s)`` within :data:`READ_LIMIT`, else ``lost`` of the reason: a check that raises (a missing folder, an
    answer that is not HTTP) or never ends (an answer fed byte by byte, a child that holds a stopped command's pipe on
    Windows) costs its own row its verdict, never the others theirs. Its thread is left to end by itself."""
    got = []

    def run() -> None:
        try:
            got.append(f(s))
        except Exception as exc:  # noqa: BLE001 - whatever it is, the stack was not read: said, never a running one
            got.append(lost(f"could not be read ({type(exc).__name__}: {exc})"))
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(READ_LIMIT)
    return got[0] if got else lost(f"no answer in {READ_LIMIT:g} s")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def row(s: Stack, off: str = "") -> dict:
    """One stack's row: :func:`state`'s verdict, its reason in words, and when its check began (an age counted from
    it is never too young). ``known`` is False when the check gave no verdict: DOWN or OFF, and how the stack is, is
    not known. ``why`` is one printable line, through the secret scan: it may quote a command's output."""
    from . import ready, secretscan
    at = _now()
    st, why, more, known = _verdict(s, off, _kept)
    if more:
        why = f"{why}; its check did not pass: {more}" if st == "OFF" else f"not compared with its compose file: {more}"
    return {"id": s.name, "project": s.project, "state": st, "known": known,
            "why": secretscan.clean_text(ready.plain(why))[0], "at": at}


SCOPES = ("all", "watched", "project", "named")   # what a document covers


def _registry(root: Path | None) -> dict:
    """The registry's entries; :class:`StackError` where the text reads « nothing declared »: no registry, or one that
    is not a mapping, is no reading at all, and a document without a row would say that no stack exists."""
    f = projects.registry_file(root)
    if not f or not f.is_file():
        raise StackError(f"no registry to read the stacks from ({f or projects.REGISTRY} not found)")
    data = graph.load_yaml_file(f)
    if not isinstance({} if data is None else data, dict):
        raise StackError(f"the registry {f} is not a mapping of projects")
    return data or {}


# The personal sphere (LIFE-3; brain.scopes, the rule of brain serve and brain graphs --all): a data output leaves its
# projects out, since what reads one is not always the owner. brain health, in the owner's own terminal, reads them.
PERSONAL = ("of the personal sphere: brain health --json shows none of its stacks (brain health, in the owner's own "
            "terminal, does)")


def hidden(root: Path | None = None) -> frozenset[str]:
    """The projects whose stacks brain health --json never reads: the personal sphere's (brain.scopes
    ``personal_sphere``, its stores not needed here), its tree built over the very registry :func:`load` reads (with
    no root, the configuration's folder may hold another one). It fails closed: a place the tree cannot tell, and a
    project of that registry the tree does not hold, count as personal. :class:`StackError` without a registry."""
    from . import config, scopes
    names = {str(n) for n in _registry(root)}
    tree = scopes.load(projects.registry_file(root).parent, config.load(root))
    return scopes.personal_sphere(root, {}, tree).names | frozenset(names - set(tree.nodes))


def left_out(root: Path | None = None, project: str | None = None, without: frozenset[str] = frozenset()) -> list[dict]:
    """The projects (``project`` alone when given) that declare stacks of which none is read here, and why: one of
    ``without`` (:func:`hidden`), by a fixed reason that says nothing else of it; a root that does not answer
    (:func:`unreached`); a stacks file in a root this machine does not hold (:func:`uncloned`); an entry the registry
    does not load. Each why passes the secret scan, as a row's does."""
    from . import ready, secretscan
    away, far, loaded, out = uncloned(root), _unreached(root), set(projects.load(root)), []
    for name, entry in _registry(root).items():
        if project not in (None, str(name)) or not isinstance(entry, dict) or not projects.lifted(entry).get("stacks"):
            continue
        name = str(name)
        why = PERSONAL if name in without else f"{far[name]}: its stacks are not read" if name in far else \
            "its root is not on this machine: its stacks are not read" if name in away else \
            "" if name in loaded else projects.unloaded(name, root)   # read once: unloaded reads the whole registry
        if why:
            out.append({"project": name, "why": secretscan.clean_text(ready.plain(why))[0]})
    return out


def reading(reg: dict[str, Stack], names: list[str] | None, scope: str, root: Path | None = None,
            project: str | None = None, without: frozenset[str] = frozenset()) -> dict:
    """The document ``brain health --json`` prints: a row per stack read, what was asked (``scope``, one of
    :data:`SCOPES`) and the projects whose stacks are not read here, so that a stack without a row is never guessed.
    ``names``: the stacks of a ``named`` or ``project`` scope, None when none may be read (a project of ``without``,
    the projects :func:`load` left out of ``reg``). Their stacks still count where the text counts them, unseen: in
    the profile and in the dependencies (:func:`_aside`)."""
    from . import machine
    left = left_out(root, project, without)
    full = _aside(root, without, reg)
    chosen = [] if names is None or (scope == "project" and not names) else \
        _chosen(reg, names, scope == "all", full)
    off = profile_off(full, root) if chosen else {}
    return {"v": HEALTH_V, "machine": machine.name(), "scope": scope,
            "stacks": [row(s, off.get(s.name, "")) for s in chosen],
            "left_out": left}


def health_json(reg: dict[str, Stack], names: list[str] | None, scope: str, root: Path | None = None,
                project: str | None = None, out=None, without: frozenset[str] = frozenset()) -> int:
    """Print :func:`reading`; the exit code is the text's for the stacks it gives a row."""
    doc = reading(reg, names, scope, root, project, without)
    print(json.dumps(doc, ensure_ascii=False, indent=1), file=out or sys.stdout, flush=True)
    return max((_rc(r["state"]) for r in doc["stacks"]), default=0)


def expand(reg: dict[str, Stack], names: list[str]) -> list[str]:
    """``names`` with each bundle's name replaced by its components (a stack's own name wins)."""
    out: list[str] = []
    for n in names:
        mine = [] if n in reg else [c for c, s in reg.items() if s.bundle == n]
        out += [c for c in mine or [n] if c not in out]
    return out


def of_project(reg: dict[str, Stack], project: str, names: list[str]) -> list[str]:
    """``names``, each one ``project``'s, or every stack ``project`` declares when none is named (``--project``)."""
    mine = [n for n, s in reg.items() if s.project == project]
    other = [n for n in names if n not in mine]
    if other:
        raise StackError(f"{', '.join(other)}: not a stack of {project} (it declares {', '.join(mine) or 'none'})")
    return list(names) or mine


def main(cmd: str, names: list[str], every: bool = False, root: Path | None = None, force: bool = False,
         project: str | None = None, as_json: bool = False) -> int:
    """``brain up / down / health``; ``project`` (``--project``) narrows them to its stacks, every one of them when
    none is named (their dependencies still start first); ``as_json``: health as one document (:func:`reading`),
    without the personal sphere's stacks (:func:`hidden`)."""
    try:
        without = hidden(root) if cmd == "health" and as_json else frozenset()
        reg = load(root, without)
        scope = "named" if names else "project" if project else "all" if every else "watched"
        names = expand(reg, names)
        if project in without:
            if names:
                raise StackError(f"{', '.join(names)}: not read: --json reads no stack of {project}, of the personal "
                                 "sphere")
            return health_json(reg, None, scope, root, project, without=without)
        if project:
            names = of_project(reg, project, names)
            if not names and not as_json:
                print(f"no stack declared by {project}")
                return 0
        if cmd == "up":
            return up(reg, names, force=force)
        if cmd == "down":
            return down(reg, names)
        if as_json:
            return health_json(reg, names, scope, root, project, without=without)
        return health(reg, names, every, root=root)
    except StackError as exc:
        print(f"brain {cmd}: {exc}", file=sys.stderr)
        return 2


# The SessionStart hook: the watched stacks that are down, within a fixed budget, and a silent alerts pass (the
# dead-man of brain.schedule); silent when all is well.

def watched_down(reg: dict[str, Stack], budget: float = HOOK_BUDGET, told=None) -> list[str]:
    """The watched stacks that are down, « - name (project): why » each, within ``budget`` seconds in all. ``told``
    (:func:`_told`): whether the caller may be told of a project; the down stacks of the others are checked last and
    only counted, on a line of their own."""
    end = _clock() + budget
    off = profile_off(reg) if any(s.watch for s in reg.values()) else {}
    named = {s.name: told is None or bool(told(s.project)) for s in reg.values() if s.watch and s.name not in off}
    rows, others = [], 0
    for name in sorted(named, key=lambda n: not named[n]):   # stable: the registry's order in each half
        left = end - _clock()
        if left <= 0:
            break
        s = reg[name]
        why = check(s, min(HOOK_URL_TIMEOUT, left), min(HOOK_CMD_TIMEOUT, left))
        if why and named[name]:
            rows.append(f"- {s.name} ({s.project}): {why}")
        others += bool(why) and not named[name]
    return rows + ([f"{others} watched stack(s) of the personal sphere down (brain health, in the owner's terminal, "
                    "says which)."] if others else [])


def _down_report(rows: list[str]) -> list[str]:
    """What the hook says of :func:`watched_down`'s rows: the named stacks with the command that starts them, then the
    count of the others."""
    down = [r for r in rows if r.startswith("- ")]
    names = " ".join(r[2:].split(" ", 1)[0] for r in down)
    said = [f"{len(down)} watched stack(s) down. `brain up {names}` starts them (allowed without a prompt); `brain "
            "health --all` shows every stack.\n" + "\n".join(down)] if down else []
    return said + [r for r in rows if r not in down]


def _told(cwd: str | Path):
    """Whether a session in ``cwd`` may be told a project's name, by its name (LIFE-3): not that of a project of the
    personal sphere (brain.scopes ``personal``), which says what the sphere holds, unless the session works in it.
    brain health lists every stack. The tree is read at the first name asked, the session's project (git runs) at the
    first personal one."""
    from . import scopes, workspace
    tree = functools.cache(scopes.load)
    here = functools.cache(lambda: workspace.session_project(cwd))
    return lambda name: not scopes.personal(tree(), name) or (here() is not None and here().name == name)


def _silent_pass(told) -> str:
    """The line of a silent alerts pass (brain.schedule ``hook_line``); without the schedule's name when a project of
    the personal sphere declares it and the session does not work there (``told``, :func:`_told`): the alarm stays, its
    details are left out."""
    from . import projects, schedule
    reg = projects.load()
    line = schedule.hook_line(reg)
    if not line:
        return ""
    if all(told(n) for n in reg):
        return line
    return schedule.hook_line({n: p for n, p in reg.items() if told(n)}) or (
        "The alerts pass is silent on this machine (brain schedule list, in the owner's terminal, says which).")


def hook_contract_notes() -> list[str]:
    """The hook contract's health lines (wi-brain-hook-contracts): the plugin copy's bash hooks (their brain_version,
    as BRAIN_HOOK_VERSION) against the engine this Python imports, and two ``.brain`` folders (brain.paths.home_folders)
    when $BRAIN_HOME is unset. A hook older than 0.3.2 passes no version: nothing is said of it."""
    from . import __version__
    from .paths import home_folders
    out = []
    hook = os.environ.get("BRAIN_HOOK_VERSION", "").strip()
    if hook and hook != __version__:
        out.append(f"This session's brain hooks are {hook} while the engine is {__version__}: a session keeps the "
                   "plugin copy it started with. Restart the session; if a new session says it again, run brain sync "
                   "(the plugin) or brain update (the engine).")
    homes = home_folders()
    if len(homes) > 1:
        out.append("Two .brain folders: " + " and ".join(str(h) for h in homes) + f". The engine uses {homes[0]}; "
                   "move what the other holds there and remove it, or set BRAIN_HOME to the one to keep.")
    return out


def _filling(sid: str) -> tuple[list[str], object]:
    """(/tmp or the home disk filling, what to call once it is printed): brain.tempfull (wi-brain-temp-full-alert), a
    stat per filesystem."""
    try:
        from . import tempfull
        full, printed = tempfull.notice(sid, start=True)
        return ([full] if full else []), printed
    except Exception as exc:  # noqa: BLE001 - one report's error never drops the others
        from .capture import _log_error
        _log_error("temp-full", exc)
        return [], None


def hook_main(argv: list[str], stdin=None) -> int:
    """SessionStart hook: the down watched stacks as additionalContext, those the session's folder may be told of
    (:func:`_told`), and first /tmp or the home disk filling (brain.tempfull); nothing when all is well. Never fails: an error goes to <BRAIN_HOME>/ledger/errors.log."""
    try:
        from .capture import _log_error
        from .midsession import read_payload
        try:
            payload = read_payload(stdin)
        except ValueError:   # not JSON: the hook's own folder
            payload = {}
        cwd = str(payload.get("cwd") or ".")
        (parts, printed), told = _filling(str(payload.get("session_id") or "")), _told(cwd)
        try:
            parts.extend(_down_report(watched_down(load(), HOOK_BUDGET, told)))
        except Exception as exc:  # noqa: BLE001 - one report's error never drops the other
            _log_error("stacks-health", exc)
        try:
            silent = _silent_pass(told)
            if silent:
                parts.append(silent)
        except Exception as exc:  # noqa: BLE001
            _log_error("alerts-dead-man", exc)
        try:   # what capture counted of Claude Code's formats that brain does not read (wi-brain-external-contracts)
            from .capture import contract_notes
            parts.extend(contract_notes())
        except Exception as exc:  # noqa: BLE001
            _log_error("contracts-health", exc)
        try:   # COMPAT-4: the public and secrets guards fail closed on an unexpected configuration
            from . import config
            why = config.unexpected()
            if why:
                parts.append(f"The public and secrets guards refuse every git commit and git push: {why}")
        except Exception as exc:  # noqa: BLE001
            _log_error("guards-health", exc)
        try:   # a Claude account no seat keeps (wi-brain-seat-account-detect)
            from . import seat
            parts.extend(f"brain seat: {said}" for said in seat.notice(os.environ))
        except Exception as exc:  # noqa: BLE001
            _log_error("seat-account", exc)
        try:
            parts.extend(hook_contract_notes())
        except Exception as exc:  # noqa: BLE001
            _log_error("hook-contract", exc)
        if parts:
            text = "\n".join(parts)
            event = argv[0] if argv else "SessionStart"
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}},
                             ensure_ascii=True))
            sys.stdout.flush()
            if printed:   # remembered once out: a hook killed before says it again at the next look
                printed()
    except BaseException as exc:  # noqa: BLE001 - a hook never breaks a session start, SystemExit included
        from .capture import _log_error
        _log_error("stacks-health", exc)
    return 0
