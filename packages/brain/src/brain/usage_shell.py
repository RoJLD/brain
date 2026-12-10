"""How the token ledger (brain.usage) reads a tool call: a shell command's programs and subcommands (``git push``,
``gh pr create``, ``python -m pytest``, never their arguments) and a message's phase from its tool calls, the
strongest first (merge, review, test, build, ship, wait, explore). Standard library only; ``usage.commands`` and
``usage.phase_of`` stay (the same objects), as their readers use them."""

from __future__ import annotations

import re

SHELL_TOOLS = ("Bash", "PowerShell")
_STRENGTH = ("merge", "review", "test", "build", "ship", "wait", "explore")  # the strongest first

_SPLIT_RE = re.compile(r"&&|\|\||;|\||\n")
_QUOTED_RE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")  # a separator between quotes splits nothing
_SUB_RE = re.compile(r"^[a-z][a-z0-9-]*$")
_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_TWO_LEVELS = {"gh", "brain"}
_SUBCOMMANDS = {"git", "gh", "brain", "npm", "pip", "docker", "uv", "cargo", "go", "kubectl", "claude", "winget",
                "choco", "schtasks", "systemctl", "pnpm", "yarn", "conda"}
_QUIET = {"cd", "echo", "true", "set", "export", "sleep", "pushd", "popd", "printf", "write-host", "write-output",
          "for", "done", "fi", "esac", "case", "foreach", "local", "function"}  # no program in that part
_PREFIXES = {"do", "then", "else", "elif", "if", "while", "until", "time", "!", "exec", "sudo", "nohup"}  # before one
_MERGE_RE = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?(?:merge|rebase|pull|cherry-pick|mergetool)\b|\bgh\s+pr\s+merge\b"
                       r"|--theirs|--ours")
_REVIEW_RE = re.compile(r"\bgh\s+pr\s+(?:view|diff|checks|review)\b|\bgh\s+api\b.*\b(?:comments|reviews)\b"
                        r"|\bgit\s+(?:-C\s+\S+\s+)?diff\b")
_TEST_RE = re.compile(r"\b(?:pytest|unittest|tox|nox|ruff|mypy|flake8|pyright|vitest|jest)\b|\bnpm\s+(?:run\s+)?test\b"
                      r"|\b(?:go|cargo)\s+test\b|\bbrain\s+(?:check|record\s+check|audit)\b")
_SHIP_RE = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?(?:add|commit|push|tag|worktree\s+remove)\b"
                      r"|\bgh\s+pr\s+(?:create|edit)\b"
                      r"|\bbrain\s+(?:item|journal|adr|decision|refresh|sync|features|milestone|record|cost)\b")
_BUILD_RE = re.compile(r"\bsed\s+-i\b|\bcat\s*>|>\s*\S+\.(?:py|md|ya?ml|json|toml|txt|ps1|sh|js|ts)\b|\btee\b"
                       r"|\bpip\s+install\b|\bSet-Content\b|\bOut-File\b")
_BUILD_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
_SHIP_TOOLS = {"mcp__ccd_turn__update_plan", "mcp__ccd_turn__wrap_up", "TodoWrite", "mcp__ccd_pr__bind_pr"}
_WAIT_TOOLS = {"AskUserQuestion"}
_REVIEW_WORDS = re.compile(r"review|verif|audit|simplif|security|findings", re.I)
# a shell command's phase: the first of these its text matches, else explore
_SHELL_PHASES = (("merge", _MERGE_RE), ("review", _REVIEW_RE), ("test", _TEST_RE), ("build", _BUILD_RE),
                 ("ship", _SHIP_RE))
# the tools whose name alone says the phase (the sets are disjoint)
_TOOL_PHASES = {**dict.fromkeys(_BUILD_TOOLS, "build"), **dict.fromkeys(_SHIP_TOOLS, "ship"),
                **dict.fromkeys(_WAIT_TOOLS, "wait"), "mcp__ccd_host__sync_with_base_branch": "merge",
                "ReportFindings": "review"}


# --- commands ---

def commands(cmd: str) -> list[str]:
    """The program and subcommand of each part of a shell command (``git push``, ``gh pr create``,
    ``python -m pytest``), never its arguments; a heredoc's body is not a command."""
    if not isinstance(cmd, str):
        return []
    first = cmd.split("\n", 1)[0]
    text = _QUOTED_RE.sub(lambda m: re.sub(r"[|;&\n]", " ", m.group(0)), first if "<<" in first else cmd)
    return [p for p in (_program(seg) for seg in _SPLIT_RE.split(text)) if p]


def _words(seg: str) -> list[str]:
    """A part's words from its program on: grouping marks dropped, ``VAR=value`` and the keywords before a program
    (do, then, if, sudo...) skipped, a quoted program path unquoted."""
    words = [w for w in seg.strip().split() if w not in ("&", "(", ")", "{", "}")]
    while words and (_ASSIGN_RE.match(words[0]) or words[0] in _PREFIXES):
        words.pop(0)  # VAR=value, do, then, if...: the command follows
    if words and words[0][:1] in ("'", '"') and words[0][-1:] == words[0][:1]:  # a quoted program path
        words[0] = words[0][1:-1]
    return words


def _program(seg: str) -> str:
    """The program and subcommand of one part of a command; '' when the part runs none (a comment, a flag, a
    variable, a redirect, a quiet word)."""
    words = _words(seg)
    if not words or words[0].startswith(("#", "-", "$", "'", '"', "<", ">")):
        return ""
    prog = re.split(r"[\\/]", words[0].strip("'\"&"))[-1].lower().removesuffix(".exe")
    if not prog or prog in _QUIET:
        return ""
    return _with_subcommands(prog, words[1:])


def _with_subcommands(prog: str, rest: list[str]) -> str:
    """``git push``, ``gh pr create``, ``python -m brain item``: the subcommands of a program that has them (two levels
    for gh and brain), ``git -C dir`` and ``python -m`` read through."""
    if prog in ("git", "gh") and rest[:1] == ["-C"]:
        rest = rest[2:]
    if prog in ("python", "python3", "py") and rest[:1] == ["-m"] and len(rest) > 1:
        prog, rest = f"python -m {rest[1]}", rest[2:]
    if prog not in _SUBCOMMANDS and not prog.endswith(" brain"):
        return prog
    subs = []
    for w in rest[:2 if prog in _TWO_LEVELS or prog.endswith(" brain") else 1]:
        if not _SUB_RE.match(w):
            break
        subs.append(w)
    return " ".join([prog, *subs])


# --- phases ---

def phase_of(uses: list[dict]) -> str:
    """The phase of a message from its tool calls, the strongest one ('' without a call)."""
    found = {use_phase(u.get("name") or "", u.get("input") or {}) for u in uses}
    return next((p for p in _STRENGTH if p in found), "")


def use_phase(name: str, inp: dict) -> str:
    """The phase of one tool call: a shell command's by its text, a tool's by its name, a skill's or an agent's by
    the words that name a review."""
    if name in SHELL_TOOLS:
        cmd = str(inp.get("command") or "")
        return next((p for p, rx in _SHELL_PHASES if rx.search(cmd)), "explore")
    if name in _TOOL_PHASES:
        return _TOOL_PHASES[name]
    if name == "Skill":
        skill = str(inp.get("skill") or "")
        return "review" if _REVIEW_WORDS.search(skill) else "ship" if "close" in skill else "explore"
    if name in ("Agent", "Task"):
        what = f"{inp.get('subagent_type', '')} {inp.get('description', '')}"
        return "review" if _REVIEW_WORDS.search(what) else "explore"
    return "explore"
