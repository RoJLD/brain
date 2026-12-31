"""A session starts no session with fewer guards than its own (wi-brain-guard-headless-session, threat T53): the owner
guard (brain.guards.check_owner) refuses, as ``security-settings``, a ``claude`` command of a shell call that would
start a session

- with the permissions skipped: ``--dangerously-skip-permissions``, ``--allow-dangerously-skip-permissions``, or a
  ``--permission-mode`` that lets more through (``acceptEdits``, ``auto``, ``bypassPermissions``, a word that is no
  mode) and is not the one the owner set for every session (``permissions.defaultMode`` of the user's settings);
- without the owner's hooks: ``--bare``, ``--safe-mode``, ``--restricted``, ``--setting-sources`` without ``user``,
  ``--settings`` whose file or text the guard cannot read or that sets anything but what :data:`SETTINGS` and
  :data:`PERMISSIONS` name (a brief's narrower rules, ``brain permissions render``'s, pass), and the variables of
  :data:`VARIABLES` given in the same call.

Read past wrappers, launchers, nested shells and ssh, in both shells (brain.guards.actions). A mode that asks as much
or more (``plan``, ``manual``, ``default``, ``dontAsk``) passes, as does a plain ``claude -p``: that session loads the
owner's settings, so the hooks run in it. An option the call names while a word of the ``claude`` command cannot be read
(an array, ``$@``, a splat, ``xargs``) is taken for that word's. Not seen (docs/guards.md, « A session that starts
another »): a script file that runs the command, an option read from a file, a variable set by an earlier call, an agent's definition
(``--agents``) that names a mode, and ``--allowedTools``, which grants tools and leaves the hooks on. Standard library
only."""

from __future__ import annotations

import json
import os
import re

CATEGORY = "security-settings"   # never grantable, and not lifted by the override (brain.guards.UNLIFTED)
PROGRAMS = ("claude", "claude-code")
CLI_SCRIPT = re.compile(r"(?i)[\\/]claude-code[\\/](?:.*[\\/])?(?:cli|start)\.[cm]?js$")   # node .../claude-code/cli.js
VERSION = re.compile(r"(?<=.)@[^/@]*$")   # npx @anthropic-ai/claude-code@2
# first words that start no session (only as the first word: after an option, one may be the option's value)
NO_SESSION = ("plugin", "plugins", "mcp", "config", "doctor", "update", "upgrade", "install", "auth", "setup-token")
SKIPS = ("--dangerously-skip-permissions", "--allow-dangerously-skip-permissions")
NO_HOOKS = ("--bare", "--safe-mode", "--restricted")
CAREFUL = ("default", "manual", "plan", "dontask")   # the modes that ask as much as the default, or more
VARIABLES = re.compile(r"(?i)\b(CLAUDE_CODE_(?:SIMPLE|SAFE_MODE|RESTRICTED|(?:\w+_)?DANGEROUSLY_SKIP_PERMISSIONS)|CLAUDE_CONFIG_DIR)\b['\"}]?\s*[=,]")
SETTINGS = ("$schema", "permissions", "model", "language")   # what a --settings may set
PERMISSIONS = ("allow", "ask", "deny", "additionaldirectories", "defaultmode", "disablebypasspermissionsmode")
MAX_SETTINGS = 1_000_000   # a bigger file is not read
# a word that holds something the guard does not know: an array, the arguments of a function or a script, PowerShell's
# splat, what a command prints, a variable that kept its name once the call's own assignments were read
# (brain.guards.actions), or the sign alone that this reading leaves of an unquoted ${name} and of @(...)
UNREAD = re.compile(r"[$`]|^@")
# words a command makes, unquoted, beside claude; claude run on the words that xargs reads
MADE = re.compile(r"(?i)\bclaude(?:-code)?(?:@\S*)?(?:\.\w+)?(?:[ \t]+[^\s\"'$`;|&]+)*[ \t]+(?:\$\(|`)|\bxargs\b[^|;&]*\bclaude\b")
OPTIONS = (*SKIPS, *NO_HOOKS, "--permission-mode", "--setting-sources", "--settings")
WORD = re.compile(r"(?<![\w-])--[a-z][a-z-]+(?![\w-])")   # an option, or the start of one whose rest is held elsewhere


def _values(args: list[str], name: str) -> list[str]:
    """Every value ``args`` give the option ``name`` (``--x v``, ``--x=v``); '' for one with none."""
    out = []
    for i, a in enumerate(args):
        if a == name:
            out.append(args[i + 1] if i + 1 < len(args) else "")
        elif a.startswith(name + "="):
            out.append(a[len(name) + 1:])
    return out


def session_args(prog: str, args: list[str]) -> list[str] | None:
    """The options of a ``claude`` command that starts a session, up to a ``--``; None for another command."""
    if prog in ("node", "bun", "deno"):
        at = next((i for i, a in enumerate(args) if CLI_SCRIPT.search(a)), None)
        if at is None:
            return None
        args = args[at + 1:]
    elif VERSION.sub("", prog) not in PROGRAMS:
        return None
    if args and args[0] in NO_SESSION:
        return None
    return args[:args.index("--")] if "--" in args else args


def _owner_mode() -> str:
    """The permission mode the owner set for every session (``permissions.defaultMode`` of the user's settings)."""
    from . import permissions
    try:
        data = json.loads((permissions.claude_home() / "settings.json").read_text(encoding="utf-8-sig"))
        return str(data["permissions"]["defaultMode"]).lower()
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def _more_mode(mode: str) -> bool:
    """Whether ``mode`` lets more through than the owner's default."""
    return mode.lower() not in CAREFUL and (not mode or mode.lower() != _owner_mode())


def _settings_why(value: str, path: str) -> str:
    """Why a ``--settings`` value (JSON text, or the file ``path``; '' when it cannot be read here) is refused, or ''."""
    text = value
    if not value.lstrip().startswith("{"):
        try:
            if not path or os.path.getsize(path) > MAX_SETTINGS:
                return "a file the guard cannot read"
            with open(path, encoding="utf-8-sig") as f:
                text = f.read()
        except (OSError, ValueError):
            return "a file the guard cannot read"
    try:
        data = json.loads(text)
    except ValueError:
        return "settings the guard cannot read"
    if not isinstance(data, dict):
        return "settings the guard cannot read"
    rules = data.get("permissions", {})
    if not isinstance(rules, dict):
        return "settings the guard cannot read"
    other = [k for k in data if k.lower() not in SETTINGS]
    other += [f"permissions.{k}" for k in rules if k.lower() not in PERMISSIONS]
    if other:
        return f"it sets {', '.join(other[:3])}"
    modes = [str(v) for k, v in rules.items() if k.lower() == "defaultmode"]
    return next((f"it sets the mode {m}" for m in modes if _more_mode(m)), "")


def _hidden(opts: list[str], command: str) -> str:
    """An option the call names and does not give ``claude`` in plain words, when one of claude's words cannot be read:
    that word may hold it. '' otherwise: a prompt in a variable passes while the call names no such option."""
    if not (any(UNREAD.search(a) for a in opts) or MADE.search(command)):
        return ""
    text = re.sub(r"[\\`^]\r?\n|['\"\\]", "", command)
    left = [w for w in WORD.findall(text) if any(o.startswith(w) for o in OPTIONS)]
    for a in opts:
        if a.partition("=")[0] in left:
            left.remove(a.partition("=")[0])
    return left[0] if left else ""


def why(prog: str, args: list[str], command: str, resolve) -> str:
    """What makes the session that the simple command starts one with fewer guards, or ''. ``command``: the call's whole
    text, for a variable given beside it; ``resolve``: a path as the command would open it, '' when it is not here."""
    opts = session_args(prog, args)
    if opts is None:
        return ""
    flag = next((a for a in opts if a.partition("=")[0] in SKIPS + NO_HOOKS), "")
    if flag:
        return flag
    for mode in _values(opts, "--permission-mode"):
        if _more_mode(mode):
            return f"--permission-mode {mode}".rstrip()
    for sources in _values(opts, "--setting-sources"):
        if "user" not in re.split(r"[,\s]+", sources.lower()):
            return f"--setting-sources {sources}".rstrip() + " (the user's settings left out)"
    for value in _values(opts, "--settings"):
        said = _settings_why(value, "" if value.lstrip().startswith("{") else resolve(value))
        if said:
            return f"--settings ({said})"
    hidden = _hidden(opts, command)
    if hidden:
        return f"{hidden}, named beside a word of its command that cannot be read (write the options in plain words)"
    named = VARIABLES.search(command)
    return f"{named.group(1)} set for it" if named else ""
