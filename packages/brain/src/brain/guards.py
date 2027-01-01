"""PreToolUse guards, run by the core plugin's hooks: ``guard.py`` with the hook's JSON on stdin (standard library,
and PyYAML for the registry). They refuse at zero token what a rule used to forbid in words.

Hook payload fields (Claude Code hooks reference, 2026-11-01): tool_name, tool_input.command (Bash, PowerShell),
tool_input.file_path (Edit, Write, MultiEdit) or notebook_path (NotebookEdit), cwd, session_id, tool_use_id. A refusal
is one JSON line on stdout, ``permissionDecision: deny`` with a one-line reason the model reads, signed with the core
plugin's name (config.json adapters.claude); a call that passes prints nothing. A command the desktop app's
``run_in_terminal`` types into the owner's Terminal panel (tool_input.command, cwd) is judged as a shell call, PowerShell
on Windows, else bash (TERMINAL_TOOL), in its cwd, else the session's; the command of the Monitor tool
(tool_input.command; when it opens a WebSocket, its address, by the egress guard alone) as a Bash one (MONITOR_TOOL). Nine guards, in this order:

- ``production``: no tool edit under a production checkout (``production:`` in the Brain's projects.yaml), and no git
  command that changes one: commit, checkout, switch, restore, reset, merge, rebase, stash (but list, show), push,
  pull without --ff-only, cherry-pick, revert, am, apply, rm, mv, clean, and gh pr checkout. Reads, fetch, pull
  --ff-only, worktree, branch, log, status, diff and show pass. No shell write into one either (wi-brain-guard-shell-
  writes): a redirection (>, >>, 2>, &>), a program that writes the files it names (rm, cp, mv, touch, tee, sed -i,
  dd of=, tar x...), a PowerShell cmdlet (Set-Content, Out-File, Remove-Item, Copy-Item...), inline code that
  writes (python -c, node -e, perl -e) and the commands of bash -c, pwsh -Command and cmd /c; /dev/null, NUL and
  $null pass, and so do scripts (what a program writes by itself is not seen). A worktree or repo nested under a
  production checkout (a .git between them) is not production. A call is judged in the folder it runs in: the last
  cd before it, or its -C, with the variables the command assigned before it expanded; a folder that cannot be
  resolved stays the session's, and so does a target that cannot.
- ``owner``: nothing only the owner does (config.json's identity.owner). The list is brain.permissions' never-grantable
  categories (the engine's NEVER, extended by permissions.yaml's never:, one source): a category's deny rules (Claude
  Code's syntax, matched on every simple command) and, for the categories it knows by name, the shapes of their
  commands: visibility (gh repo create --public, gh repo edit --visibility, gh gist create --public, the REST and
  GraphQL calls), keys (gh secret set|delete, gh auth token, brain ipc otel-headers, ssh-keygen, age-keygen, gpg's secret keys, cmdkey,
  Set-Secret, kubectl create secret and Secret manifests), accounts (gh auth login|logout|refresh, docker, npm, az,
  gcloud and argocd logins, local users), scheduled (schtasks /create|/change|/delete, Register-ScheduledTask and
  its kin, brain schedule install --apply, services, crontab but -l, at, systemctl enable, Run keys, a file written
  where it starts on its own, the desktop app's scheduled-tasks tools), arming (--arm), installer (install.ps1 -Apply).
  The engine's own gestures (brain usage allow, handover root, schedule install --apply, ipc otel-headers; what
  decrypts, T05: vault open, drill, reseal --apply, and other programs' age and gpg -d, sops's decrypting forms and
  the OS keystores' readers; under config.json guards.owner_strict also vault device init and forget-previous,
  update, uninstall --apply, queue apply) are brain.gestures' one list, judged first: one in a never-grantable category is an action the
  owner can queue, any other is refused naming the owner's terminal. A category the file does
  not declare is not guarded; money and legal have no command, only their deny rules. Under config.json
  guards.refuse_token_read (off by default), its check ``token`` (brain.tokenguard) refuses a Read, Grep, tool edit
  or shell call that reaches the machine's IPC token file (Read and Grep: the opt-in hook tokenguard.sh). Also
  refused: setting BRAIN_GUARD_ALLOW for later sessions (setx, the registry, Claude Code's settings, a shell profile; check override),
  and a write into the proofs of the brain's home, the stamps and caches the guards and the merge gate read (brain.stampguard;
  check override).
  A session's Remote Control and permission mode (security-settings, never lifted) are refused but in Remote Control's
  three exceptions (wi-brain-guard-rc-archive, remote_control): off on a finished session the caller started; at a
  handover between Brain coordinators, on for the coordinator the caller started to succeed it and off on itself,
  once its hand-over note is in <BRAIN_HOME>/handover/ (a successor with no transcript yet counts as starting for
  HANDOVER_START_S after its app file's createdAt; a chain root the owner marked, brain handover root, hands over
  without a name; brain handover root and a write into its file are the owner's); each one passes logged as
  decision allowed (asked at level ask) with its case. The desktop app's archive_session
  (wi-brain-coordinator-handover-no-prompt, archive) passes the guard's conditions only for a finished session the
  caller started or its predecessor at a hand-over, with no child blocking, its PRs merged or closed and its worktree
  clean (logged with its case, child or predecessor), and, under config.json automation.archive_scope chain, one a
  coordinator the caller relieved started, when nothing of it is in doubt (case chain); any other call, and an error,
  gets ask: the card no allow rule lifts. Inside the conditions of both, the gesture's automation level decides (brain.automation.enforce: manual
  refused, ask the guard's ask, auto allowed with no card). Both
  read the app's session files at the call, never the index's cache, and a session's write into those files, their
  folders, that cache or a transcript is refused (app_files); git runs on the target's folder with no program of its repo
  (_git_env, _git_runs_why).
- ``power`` (wi-brain-power-guard, TOPO-2): no act on a machine or the cluster: machine (shutdown, reboot, sleep,
  Stop-Computer, systemctl and loginctl power verbs, boot arming by bcdedit, efibootmgr or ipmitool), node (the verbs
  but reads of the platform's node lifecycle CLIs, config.json's power.node_clis, a kubectl-<name> one as kubectl
  <name> too; Σ-NODE-POWER-CORE's scripts, k3s-killall, stopping k3s or a service of power.node_services), wake
  (Wake-on-LAN, a magic packet), bot (the /power bot), cluster (kubectl writes but in the brain namespace on manifests
  it reads, node actions, helm writes, argocd writes but the Brain's own application).
  A cluster write passes only in the brain namespace (the last -n or --namespace, or each manifest's own), naming
  no kind but the namespaced ones the guard knows, with every -f manifest read and not written by the same command.
  Both see through wrappers (sudo, env, timeout, gsudo, doas), launchers (wsl, chroot, nsenter, uv run, npx, eval,
  su -c, runas, ansible -a), nested shells (bash -c, pwsh -Command and -File, cmd /c, iex), Start-Process, start,
  ssh's remote command (its options after the host skipped), and what a command feeds a shell reading stdin (a
  heredoc, a here-string, echo's words, a string piped to iex). A refusal is an action for the owner, recorded with
  its exact command (the outermost simple command, quoted for the session's shell), its folder and a ref
  (guard-<sha1>): the reason names ``brain queue add --kind action --guard <ref>``, which writes it into their queue
  (the cockpit's Apply), and brain queue lists the ones not queued yet.
- ``third-party`` (wi-brain-guard-third-party, EXT-6): a session never installs or runs a third-party kit. Refused: a
  download fed to a shell or an interpreter (``download``: curl | sh, wget -qO- | bash, curl | python3 -, curl | bash
  /dev/stdin, curl | source /dev/stdin, bash <(curl ...), source <(curl ...), sh -c "$(curl ...)", eval "$(curl
  ...)" or unquoted, bash <<<"$(curl ...)", iwr | iex, irm | iex, iex (iwr ...), a WebClient's DownloadString to
  iex), ``claude plugin install NAME@MARKETPLACE`` (and its --marketplace SOURCE) and ``claude plugin marketplace add
  SOURCE`` outside the owner's list (``plugin``: config.json's adapters.claude.sources, marketplace names and sources,
  plus the brain's own marketplace, source repo and folder; claude's global options before plugin read too), and
  ``skills add`` (``skills``: npx, bunx, bun x, pnpm dlx; its --list passes). It sees what the power guard sees
  (wrappers, launchers, nested shells, ssh, what a command feeds a shell); a download to a file (curl -o), or read
  as data by a script named first (python3 analyze.py <(curl ...)), passes. A refusal is an action for the owner
  with the call's exact command, as the owner guard's. The owner's own terminal is never seen: a hook judges a
  session's tool calls only.
- ``attribution``: no ``Co-Authored-By: Claude`` or ``Generated with Claude Code`` line in a git commit message or a
  gh pr create|edit title or body (arguments, heredocs, here-strings, -F and --body-file files), whatever precedes it
  on its line but letters (an emoji, a bullet). The hook's JSON is read as UTF-8 bytes (midsession.read_payload), so a
  Windows console codepage turns no non-ASCII text into letters.
- ``secrets``: no key in what a git commit records: the staged diff, plus what commit -a, the paths the commit names
  or a git add earlier in the same command stages. gitleaks scans the index when it is on the PATH, else the
  patterns of brain.secretscan (an assignment counts when its value is quoted or ends the line). A line marked
  ``gitleaks:allow`` passes. So does a line that is only the SHA-256 of a file of the same repo (``"src/token.ts":
  "<64 hex digits>"``, a copied folder's manifest), once the file it names is read and gives that digest
  (is_file_digest); any other value of that shape is refused. During a merge, a finding whose lines are word for word
  in the same file of a merged branch came with that branch and passes (Merged), never under machines/ or memory/.
- ``markers`` (wi-brain-guard-conflict-markers): no conflict marker in what a git commit (or git merge, rebase,
  cherry-pick, revert or am --continue) records: an added line of the staged diff, of commit -a's, of the paths the
  commit names or of an earlier git add's files (git add -A or -u with no path: the whole worktree), starting with
  <<<<<<< , ||||||| or >>>>>>> , or a bare ======= (brain.markers); during a merge, only a line new against every
  parent. A Markdown or reST setext heading (======= under a line of text) and a file under a fixtures folder pass.
  What git cannot show is an error (errors.log), never a silent pass.
- ``generated`` (wi-brain-generated-files-guard, brain.generatedguard): under config.json guards.generated (off by
  default), no git commit (or SUB --continue) in a checkout of a registry project's root that records a generated
  file outside the views' one writer (check ``views``): a view as brain.views reads one (a ``_generated_`` name,
  ``GENERATED by``` in its first lines) or a file config.json views.paths declares, added or changed. A carried store
  file, a fixture, a deletion, a file recorded as the default branch (or a merge or pick in progress) holds it and a
  commit on the writer's chore/views- branch pass; the writer itself commits from the brain process, never seen.
- ``public``: no ``git push`` to a repo of config.json's ``public.repos`` (the remote named or given as a URL, else
  the branch's upstream, else origin) until every commit it sends has the stamp of a green ``brain check --public
  --history`` (brain.public) made under the key it is checked with now: this engine's version, the hash of
  config.json's public rules, gitleaks on the PATH or not (a stamp of 0.2.5 or older has no key and is refused, with
  « rerun brain check --public --history »): the refspecs' sources, every branch with --all or --mirror, the tags with --tags or
  --follow-tags, else HEAD. A push to any other repo passes untouched. A call that runs ``brain check --public`` before
  the push is told to split them: the guard judges the whole call before its first part runs. Its ``commit`` check
  runs brain.public's line checks (the denied terms outside public.allow, e-mail addresses and home folders,
  public.patterns) on what a git commit records in a checkout whose remote is a public repo, so the owner's name in a
  test's data is refused at the commit, not at the push (the lesson les-brain-owner-name-in-fixtures). Its
  ``message`` check (brain.publictext, wi-brain-owner-name-in-public) runs them on the text a git commit, merge, tag or
  notes and a gh pr, issue, release, label or repo edit command writes to such a repo: its message, title, body and
  notes, wherever the call takes them from (a variable, a pipe, a file it wrote). Its
  ``boundary`` check (wi-brain-staged-boundary-check) refuses, in a checkout with a boundary.yaml, a git commit that
  records a file no rule classifies or an engine file gaining a denied term (brain.boundary's staged report). Its ``config``
  check makes the public and secrets checks fail closed (COMPAT-4, wi-brain-guards-fail-closed): every git commit and
  git push is refused while the configuration they read is unexpected (brain.config.unexpected: config.json
  unreadable, not an object, ``public`` not an object, a ``v`` above the known one, $BRAIN_CONFIG naming no file, or
  no config.json found although $BRAIN_PERSONAL or personal.json names a personal brain; never an unknown key), the
  reason naming the fix; guard.sh refuses them too when no Python that imports brain can run the guards.
- Advice, never a refusal (wi-brain-private-text-prepush): a git push to a public repo that the guards let through gets
  in the session's context the passages of 8 words or more that the lines its commits add (those the remote has not)
  share with the owner's rules and notes on this machine (brain.privatetext), by file, line and source: reworded in
  their PR, not before the tag. The ledger records it as ``public:private-text``, decision warned.
- A warning, never a refusal: a Bash heredoc that holds a doubled backslash and writes a file or feeds an
  interpreter, on Windows, gets a note in the session's context (additionalContext): through the Bash tool the
  doubled backslash has arrived single; Write or Edit, or a byte check after (the lesson
  les-brain-heredoc-backslashes). The ledger records it as ``heredoc:backslash``, decision warned.
- ``branches`` (wi-brain-tidy): no branch named outside the allowed list, config.json's ``branches.allowed`` (else
  the engine's BRANCHES; a prefix ending in /, or a pattern with <slug>, <host>, <date>), main and master always
  passing, in a repo of the registry (its checkouts and their worktrees, or gh's --repo naming one's origin): the name
  git checkout -b|-B|--orphan, git switch -c|-C|--orphan, git worktree add -b|-B (or the folder's name it takes
  without -b), git branch NAME or -m|-c [OLD] NEW gives, and gh pr create's head branch (--head, else the folder's
  current branch). A name the command does not resolve ($b) passes. The refusal names the allowed list.
- ``merges`` (brain.mergecheck, brain.merger, brain.sameitem): a git push of a merge of main that lost what it merged
  or resolved a file against a moved main (check stale), a gh pr merge on a machine that is not config.json
  merge.merger (check merger), and, with claims on (config.json coordination.claims), a pull request opened (gh pr
  create or new, gh api's POST on .../pulls; with a body, --input, or by gh api graphql's createPullRequest:
  refused, its branch unread) while another open PR of the repo names an item its branch's changelog fragments name
  (check same-item, wi-brain-no-double-work).

- ``floor`` (wi-brain-unadopted-floor, R21, brain.floor): under config.json floor.refuse (off by default) or
  floor.only, a git push to main or master (check main), a forced push (check force), and what would lift or stop
  the floor (check config): brain.floorguard holds these checks. While the floor is on, a check that fails refuses
  the call (strict). On a floor-only machine (floor.only) a shell call runs only the floor's checks, the configuration
  and secrets checks and the owner guard's override category (check_override), and a tool edit only the override
  category and the floor's config check: no session lifts its own floor.
- ``egress`` (wi-brain-egress-guard, threat T20, brain.egress): under config.json guards.egress.on (off by default),
  an outbound call (WebFetch, WebSearch, an MCP tool of no local server; in a shell call curl, wget,
  Invoke-WebRequest, gh gist) that carries the brain's private content to a destination outside guards.egress.allow
  (check ``content``), and a git push of a registry repo to a remote outside the registry (check ``repo``). Its mode
  (guards.egress.mode) decides: ask (the owner's card, once no other guard refused the call; logged asked), refuse,
  or warn (a note, logged warned). While config.json cannot be read, it judges as if it were on and refuses. The
  outbound tool calls reach it through their own hook, egress.sh, registered when the key is on, or cannot be read; a
  floor-only machine does not run it.

Override, the owner's only: ``BRAIN_GUARD_ALLOW=production,owner,power,third-party,attribution,secrets,markers,
generated,public,branches,floor,egress``, a
guard:check pair (owner:installer, power:cluster) or ``all``, in Claude Code's own environment, which a command
cannot set; the call passes and the ledger records it. Refusals and overrides go to
``<BRAIN_HOME>/ledger/guards-<month>.jsonl`` when the ledger exists (a request for the owner creates it), with the
check that refused (edit, git, shell-write, an owner category, machine, node, wake, cluster, bot, download, plugin,
skills, attribution, secrets, markers, views, public, commit, message, boundary, config, name, stale, merger, same-item, content,
repo; backslash for the heredoc warning).

An internal error (T29, wi-brain-guard-error-fail-closed) goes to ``ledger/errors.log`` and refuses what the floor and
the owner-only registry protect (:func:`protected`): a git commit, a git push, a gesture of brain.gestures' registry
(a strict one under guards.owner_strict only), a shell call the guard cannot read (it may be one), a session's
security settings and the desktop app's scheduled-tasks tool; archive_session asks the owner's card; any other call
goes through, logged in the guards ledger too (check ``error``, decision passed) where it exists. A check that raises
refuses as its guard (check ``error``), which that guard's override lifts (``BRAIN_GUARD_ALLOW=secrets`` or
``secrets:error``); an error outside the checks refuses as the guard itself, which no override lifts: the owner runs
the call in their own terminal. While the locked floor is on (or unknown), every call is refused on an error. The
same set fails closed out of time (below), at guard.sh's backstop and when guard.sh finds no Python that imports
brain (its owner_gesture); the MCP server (brain.mcpguards) refuses on any error.

Timing by category (wi-brain-guard-timing-by-category): each run's exec event (brain.selftime) names the path the call
took, its ``category`` (CATEGORIES: edit, read, tool, remote-control, archive, and a shell call's by what it runs:
shell:push, shell:commit, shell:git, shell:gh, shell; guard.sh's own runs prefilter and cannot-run), and its
``steps``: the seconds of the config read, the parse, each check (``guard:check``), the ledger writes (record) and
the notes, the parts of 10 ms or more. :func:`category` gives the same from a payload alone, so brain perf
--categories (brain.hooktiming) also files the runs Claude Code killed at the timeout, which write no event, from the
transcript's tool call.

Soft deadline by category (wi-brain-guard-soft-deadline, the owner's decision of 2026-11-29): Claude Code kills a guard at its hooks.json timeout (30 s), and a killed guard lets the call through unchecked.
So :func:`main` judges the call in a worker thread and waits for it no longer than the call's deadline, counted from
guard.sh's first line (BRAIN_HOOK_T0): config.json ``guards.deadlines`` by category, else DEADLINES (shell 17 s, edit
5 s, tool 6 s, shell:commit and shell:push 24 s; shell:git and shell:gh read shell's, read, archive and remote-control
tool's), within DEADLINE_MIN_S and DEADLINE_MAX_S. It follows the machine, longer only (wi-brain-guard-deadline-follows-load):
the machine's own measured value for the category when it is larger (measured_deadlines), and DEADLINE_MAX_S when the
start alone took more than half of the deadline (the machine is saturated now). Out of time, the category's fail mode decides (DEADLINE_FAIL):
closed for shell:commit and shell:push (refused: out of time, retry; the secrets and public checks did not finish),
for an owner's gesture of the registry (:func:`protected`, found once the call is parsed), for a session's security
settings and the desktop app's scheduled-tasks tool, ask for archive_session (the owner's card), open for every other
call (it goes through, as a harness kill lets it); ``guards.deadline_fail`` may tighten a category (open to ask to closed), never
loosen one. A shell call not yet parsed when its time runs out counts as a commit. The run is recorded in the guards
ledger (guard ``deadline``, check its category) and its exec event gets the step ``out-of-time`` (its deadline).
guard.sh adds the backstop for what the thread cannot bound (the interpreter's start, the imports): it stops the
Python at 28 s and decides the same way.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import posixpath
import re
import shlex
import shutil
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

from . import automation, config, diffs, floor, gestures, lazyre, markers, midsession, paths, projects, public, \
    secretscan, selftime, timing

GUARDS = ("production", "attribution", "secrets", "markers", "generated", "owner", "power", "third-party", "public",
          "branches", "merges", "floor", "egress", "search")
ALLOW_ENV = "BRAIN_GUARD_ALLOW"
EDIT_TOOLS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
SHELL_TOOLS = ("Bash", "PowerShell")
CHANGING = {"commit", "checkout", "switch", "restore", "reset", "merge", "rebase", "stash", "push", "pull",
            "cherry-pick", "revert", "am", "apply", "rm", "mv", "clean"}
# git subcommands that only read, which guard.sh's pre-filter lets through without starting Python (git [-C DIR |
# --no-pager | -P] SUB, without --output or a pager option; wi-brain-hook-latency): none is in CHANGING, gives a branch
# its name, records a commit or pushes (tests/test_guards.py checks it against those tables and guard.sh's list).
GIT_READS = frozenset(("status", "log", "diff", "show", "rev-parse", "ls-files", "ls-tree", "blame", "describe",
                       "shortlog", "rev-list", "merge-base", "cat-file", "name-rev", "grep", "check-ignore",
                       "count-objects", "var", "version", "whatchanged", "show-ref", "for-each-ref"))
GIT_VALUE_OPTS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env",
                  "--attr-source"}
CD = {"cd", "chdir", "pushd", "set-location", "sl", "push-location"}
POP = {"popd", "pop-location"}
DECLARE = {"export", "declare", "typeset", "local", "readonly"}
ASSIGN = lazyre.compile(r"^([A-Za-z_]\w*)=(.*)$", re.S)
PS_ASSIGN = lazyre.compile(r"^\$(?:env:)?([A-Za-z_]\w*)=(.*)$", re.I | re.S)
VAR = lazyre.compile(r"\$(?:\{(\w+)\}|(?:env:)?(\w+))", re.I)
REDIRECT = "\0"  # starts the word segments() puts before a redirection's target: no command text can hold it
SUBSHELL = ("\x01(", "\x01)")  # the one-word segments that open and close a bash subshell, ( ... ) and $( ... )
BASH_REDIR = lazyre.compile(r"(?P<op>&>>?|<>|>>?\|?|<)(?:(?P<dup>&(?:\d+-?|-))|(?P<proc>\()|&)?")
PS_REDIR = lazyre.compile(r"(?P<op>>>?)(?P<dup>&\d)?")
# PowerShell reads \ as a path separator on every system: where os.path does not (Linux, macOS), _path reads a
# backslash left in a path as a slash (bash has dropped its own escapes by then), so that {lab}\x resolves as PowerShell
# resolves it; the words themselves are kept as typed (the owner's queue shows the exact command).
BACKSLASH_SEP = os.sep == "/"
# A cmd.exe option: slashes, then a name without a separator (/c, //J, /XD, /exclude:list.txt); /tmp/x is a path.
CMD_OPTION = lazyre.compile(r"/+[^/\\]*")
PATH_SUBST = lazyre.compile(r"\$\(\s*(mktemp|cygpath|realpath)((?:\s+-[-\w=]*)*)\s*([^()`;&|<>\n]*?)\s*\)")
ATTRIBUTION = [lazyre.compile(r"(?im)^\s*co-authored-by:.*(?:\bclaude\b|anthropic)"),
               lazyre.compile(r"(?im)^[^a-z\n]*generated (?:with|by) \[?claude\b")]   # any prefix but letters
MAX_FILE = 1_000_000


# --- reading a command -------------------------------------------------------------------------------------------

def _subst_end(command: str, i: int) -> int:
    """The index of the ) that closes the bash $( at ``i``, past nested quotes, escapes and heredoc bodies, or -1."""
    depth, tags, j, n = 0, [], i + 1, len(command)
    while j < n:
        c = command[j]
        if c == "\\":
            j += 2
            continue
        if c == "'":
            j = command.find("'", j + 1)
            if j < 0:
                return -1
        elif c == '"':
            j += 1
            while j < n and command[j] != '"':
                k = _subst_end(command, j) if command.startswith("$(", j) else j + (command[j] == "\\")
                if k < 0:
                    return -1
                j = k + 1
        elif command.startswith("<<", j) and (m := re.match(r"<<-?\s*(['\"]?)([\w.\-]+)\1", command[j:])):
            tags.append(m[2])
            j += m.end() - 1
        elif c == "\n" and tags:
            for tag in tags:
                m = re.compile(r"^[ \t]*" + re.escape(tag) + r"[ \t]*\r?$", re.M).search(command, j + 1)
                j = m.end() if m else n
            tags = []
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if not depth:
                return j
        j += 1
    return -1


def _command_subst(command: str, i: int, word: list[str], segs: list[list[str]]) -> int:
    """Read the bash $( ... ) at ``i``, if one is there (not $(( )): its text joins ``word``, its commands join
    ``segs`` between SUBSHELL[0] and SUBSHELL[1]. Returns the index past its ), or -1."""
    if not command.startswith("$(", i) or command.startswith("$((", i):
        return -1
    j = _subst_end(command, i)
    if j < 0:
        return -1
    word.append(command[i:j + 1])
    segs.extend([[SUBSHELL[0]], *segments(command[i + 2:j]), [SUBSHELL[1]]])
    return j + 1


def segments(command: str, powershell: bool = False, links: dict[int, str] | None = None) -> list[list[str]]:
    """The simple commands in ``command``, each as its words: split on unquoted newlines, ;, &, |, (, ), { and },
    with the shell's quoting (bash: '...', "..." and backslash; PowerShell: '...', "...", backtick, here-strings).
    Comments are dropped, and so are bash heredoc bodies (message text, which the attribution guard reads whole).
    A redirection (>, >>, 2>, &>, >|, <>, *>, and bash's <) becomes a word ``REDIRECT + operator`` before its file; a
    descriptor copy (2>&1, >&-) is dropped, and so is ``>`` in bash's ((...)) and [[ ... ]], where it compares. A bash
    ( or ) is a segment of its own, SUBSHELL[0] or SUBSHELL[1]; the commands of a $( ... ), quoted or not, come
    before the command, between the two, and its word keeps the text; a here-string's <<< is a word of its own. A
    path substitution ($(mktemp), $(cygpath -w
    X), $(realpath X)) stays in its word, for _expand. Given ``links``, it maps a segment's index to what joins it to
    the one before: "|" for a pipe, ";" for ;, &, &&, || or a newline, "<(" for the ( of a bash process substitution;
    an index it lacks is joined otherwise (a bracket)."""
    esc = "`" if powershell else "\\"
    segs: list[list[str]] = []
    seg: list[str] = []
    word: list[str] = []
    started = False
    heredocs: list[str] = []
    arith = 0
    proc = ""   # the <( or >( just read: the ( that follows opens a process substitution
    i, n = 0, len(command)

    def end_word():
        nonlocal word, started
        if started:
            seg.append("".join(word))
        word, started = [], False

    def end_seg():
        nonlocal seg
        end_word()
        if seg:
            segs.append(seg)
        seg = []

    def redirect(i: int) -> int:
        """Read the redirection at ``i`` (its descriptor, if any, is the word before), return where it ends."""
        nonlocal word, started, proc
        fd = "".join(word) if started else ""
        if fd.isdigit() or (powershell and fd == "*"):
            word, started = [], False
        else:
            end_word()
            fd = ""
        m =(PS_REDIR if powershell else BASH_REDIR).match(command, i)
        if m["dup"]:
            return m.end()
        if m.groupdict().get("proc"):
            proc = m["op"] + "("
            return i + 1
        seg.append(REDIRECT + fd + m["op"])
        return m.end()

    while i < n:
        c = command[i]
        if powershell and command.startswith(("@'", '@"'), i) and command[i + 2:i + 3] in ("\n", "\r"):
            close = "\n" + command[i + 1] + "@"
            j = command.find(close, i + 2)
            j = n if j < 0 else j
            word.append(command[i + 2:j].lstrip("\r\n").rstrip("\r"))
            started, i = True, j + len(close)
        elif c == "'":
            j = i + 1
            while True:
                k = command.find("'", j)
                if k < 0:
                    word.append(command[j:])
                    i = n
                    break
                if powershell and command.startswith("''", k):
                    word.append(command[j:k] + "'")
                    j = k + 2
                    continue
                word.append(command[j:k])
                i = k + 1
                break
            started = True
        elif c == '"':
            i += 1
            while i < n and command[i] != '"':
                if not powershell and (j := _command_subst(command, i, word, segs)) > 0:
                    i = j
                    continue
                if command[i] == esc and i + 1 < n and (powershell or command[i + 1] in '$`"\\\n'):
                    word.append(command[i + 1])
                    i += 2
                    continue
                word.append(command[i])
                i += 1
            started, i = True, i + 1
        elif c == esc and i + 1 < n:
            if command[i + 1] not in "\r\n":
                word.append(command[i + 1])
                started = True
            i += 2
        elif c == "#" and not started:
            j = command.find("\n", i)
            i = n if j < 0 else j
        elif not powershell and command.startswith("<<<", i):   # a word of its own: bash <<<"$(curl ...)" too
            end_word()
            seg.append("<<<")
            i += 3
        elif not powershell and command.startswith("<<", i):
            m = re.match(r"<<-?\s*(['\"]?)([\w.\-]+)\1", command[i:])
            if m:
                end_word()
                heredocs.append(m.group(2))
                i += m.end()
            else:
                word.append(c)
                started, i = True, i + 1
        elif not powershell and command.startswith("((", i):
            end_seg()
            arith, i = arith + 1, i + 2
        elif not powershell and arith and command.startswith("))", i):
            end_seg()
            arith, i = arith - 1, i + 2
        elif (c == ">" or (not powershell and (command.startswith("&>", i) or c == "<"))) and not arith \
                and (powershell or seg[:1] != ["[["]):
            i = redirect(i)
        elif command.startswith("{}", i):
            word.append("{}")
            started, i = True, i + 2
        elif not powershell and (m := PATH_SUBST.match(command, i)):
            word.append(m[0])
            started, i = True, m.end()
        elif not powershell and (j := _command_subst(command, i, word, segs)) > 0:   # unquoted too: eval $(curl ...)
            started, i = True, j
        elif c == "\n":
            continued = not seg and not started   # nothing since the operator: `curl URL |` <newline> `sh` is one pipe
            end_seg()
            if links is not None and not (continued and len(segs) in links):
                links[len(segs)] = ";"
            i += 1
            for tag in heredocs:
                m = re.compile(r"^[ \t]*" + re.escape(tag) + r"[ \t]*\r?$", re.M).search(command, i)
                i = m.end() + 1 if m else n
            heredocs = []
        elif c in ";&|(){}":
            end_seg()
            if links is not None and c in ";&|" and command[i - 1:i + 1] != "|&":   # |& pipes stderr too
                links[len(segs)] = "|" if c == "|" and "|" not in (command[i + 1:i + 2], command[i - 1:i]) else ";"
            if not powershell and c in "()":
                if links is not None and c == "(" and proc:
                    links[len(segs)] = proc
                segs.append([SUBSHELL[c == ")"]])
            proc = ""
            i += 1
        elif c in " \t\r":
            end_word()
            i += 1
        else:
            word.append(c)
            started, i = True, i + 1
    end_seg()
    return segs


def _expand(text: str, env: dict[str, str | None]) -> str | None:
    """``text`` with $NAME, ${NAME} and $env:NAME replaced by the variables the command assigned before (``env``, None
    for a value it cannot know), else the environment's, and a path substitution by its path ($(mktemp) a temporary
    one, $(cygpath -w X) and $(realpath X) X); None when one is unknown or a command substitution is left."""
    def value(m):
        name = m.group(1) or m.group(2)
        v = env[name] if name in env else os.environ.get(name)
        if v is None:
            raise LookupError(name)
        return v

    def path(m):
        if m[1] == "cygpath" and re.search(r"-\w*[wm]", m[2]):
            return re.sub(r"^/([a-zA-Z])(?=/|$)", r"\1:", m[3].strip("'\"")) or m[0]
        if m[1] != "mktemp":
            return m[3].strip("'\"") or m[0]
        here = re.search(r"(?:^|\s)(?:-p|--tmpdir)", m[2]) or (m[3] and not re.search(r"(?:^|\s)-\w*t", m[2]))
        import tempfile
        return m[0] if here else os.path.join(tempfile.gettempdir(), "tmp.mktemp")

    try:
        out = VAR.sub(value, PATH_SUBST.sub(path, text))
    except LookupError:
        return None
    return None if "$" in out or "`" in out else out


def _path(arg: str, cwd: str) -> str:
    """``arg`` as an absolute path from ``cwd``: ~ and variables expanded, Git Bash's /e/... read as E:/... on Windows,
    a backslash read as a separator elsewhere (BACKSLASH_SEP); ``cwd`` itself when a variable or a command substitution
    in ``arg`` cannot be resolved."""
    expanded = _expand(arg, {})
    if expanded is None:
        return os.path.abspath(cwd)
    arg = os.path.expandvars(os.path.expanduser(expanded.replace("\\", "/") if BACKSLASH_SEP else expanded))
    return os.path.abspath(os.path.join(cwd, _drive(arg)))


GIT_BASH_DRIVE = lazyre.compile(r"^/([a-zA-Z])(?=/|$)")   # the shell's: Git Bash reads a lone /c as C:/ too
TOOL_DRIVE = lazyre.compile(r"^/([a-zA-Z])(?=/)")         # Claude Code's: /c/x is C:/x, a lone /c is \c (measured)
# what Claude Code trims from a tool's path: JavaScript's trim, exactly (its white space and line terminators; not
# U+0085 nor U+001C to U+001F, which Python's \s holds)
JS_TRIM = "\t\n\v\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
TOOL_TRIM = lazyre.compile(rf"^[{JS_TRIM}]+|[{JS_TRIM}]+$")


def _drive(path: str, pattern: re.Pattern = GIT_BASH_DRIVE) -> str:
    """Git Bash's ``/c/x`` as ``C:/x`` on Windows, where Git Bash and Claude Code open it so; ``path`` elsewhere."""
    m = pattern.match(path) if os.name == "nt" else None
    return m.group(1) + ":" + (path[2:] or "/") if m else path


def tool_path(raw, cwd: str) -> str:
    """A tool's own path (Read's or an edit's file_path, Grep's path, NotebookEdit's notebook_path) as Claude Code
    opens it from the call's working folder ``cwd`` (measured, 2026-12-20): trimmed (TOOL_TRIM), ``~`` alone or before
    a ``/`` the user's folder (``~\\x`` and ``~name/x`` are names in ``cwd``), Git Bash's ``/c/x`` the drive C: on
    Windows, in ``cwd`` too; no variable expanded. '' for no path."""
    p = TOOL_TRIM.sub("", raw) if isinstance(raw, str) else ""
    if p == "~" or p.startswith("~/"):
        p = os.path.expanduser("~") + p[1:]
    return os.path.join(_drive(cwd, TOOL_DRIVE), _drive(p, TOOL_DRIVE)) if p else ""


def _prog(word: str) -> str:
    """The program a command word names: its last path part, lowercased, without .exe; npm's Windows shims of a
    launcher, claude or skills (npx.cmd, pnpm.ps1, claude.cmd, skills.bat) are the program they start. Another
    script keeps its extension (install.ps1 is no coreutils install)."""
    name = re.split(r"[\\/]", word)[-1].lower()
    if name.endswith(".exe"):
        return name[:-4]
    stem, ext = os.path.splitext(name)
    return stem if ext in (".cmd", ".ps1", ".bat") and (stem in LAUNCHERS or stem in SHIMMED) else name


def calls(command: str, cwd: str, powershell: bool = False) -> list[tuple[list[str], str]]:
    """Each simple command of ``command`` with the folder it runs in, following cd, Set-Location, pushd and popd (the
    last one before it wins), its words expanded with the variables the command assigned before it (NAME=value,
    export NAME=value, PowerShell's $NAME = value). A redirection that writes a file comes before its command as a
    call of its own, ``[REDIRECT + operator, target]``; an input redirection (<) is dropped. A cd in a bash subshell
    ends with it."""
    out: list[tuple[list[str], str]] = []
    stack: list[str] = []
    subshells: list[str] = []
    env: dict[str, str | None] = {}
    for words in segments(command, powershell):
        if words[0] in SUBSHELL:
            if words[0] == SUBSHELL[0]:
                subshells.append(cwd)
            elif subshells:
                cwd = subshells.pop()
            continue
        marks = {k for k, w in enumerate(words) if w.startswith(REDIRECT)}
        for k in sorted(marks):
            target = words[k + 1] if k + 1 < len(words) and k + 1 not in marks else None
            if target is not None and not words[k].endswith("<"):
                out.append(([words[k], target if (x := _expand(target, env)) is None else x], cwd))
        words = [w for k, w in enumerate(words) if k not in marks and k - 1 not in marks]
        if not words:
            continue
        if powershell and words[0].startswith("$") and len(words) <= 3:
            m = PS_ASSIGN.match("".join(words))
            pairs = [m.groups()] if m else None
        elif all(ASSIGN.match(w) for w in words) or _prog(words[0]) in DECLARE:
            pairs = [m.groups() for m in map(ASSIGN.match, words) if m]
        else:
            pairs = None
        if pairs is not None:
            for name, value in pairs:
                env[name] = _expand(value, env)
            continue
        words = [w if (x := _expand(w, env)) is None else x for w in words]
        while words and re.match(r"^[A-Za-z_]\w*=", words[0]):
            words = words[1:]
        if not words:
            continue
        prog = _prog(words[0])
        if prog in CD:
            args = [w for w in words[1:] if not w.startswith("-")]
            if prog in ("pushd", "push-location"):
                stack.append(cwd)
            if args:
                cwd = _path(args[0], cwd)
            elif len(words) == 1 and prog == "cd":
                cwd = os.path.expanduser("~")
        elif prog in POP:
            cwd = stack.pop() if stack else cwd
        else:
            out.append((words, cwd))
    return out


def git_parts(words: list[str], cwd: str) -> tuple[str, str, list[str]] | None:
    """(folder, subcommand, its arguments) of a git command, after its global options (-C, --git-dir, --work-tree)."""
    i, d = 1, cwd
    while i < len(words) and words[i].startswith("-"):
        name, eq, val = words[i].partition("=")
        if name in GIT_VALUE_OPTS and not eq:
            i += 1
            val = words[i] if i < len(words) else ""
        if name in ("-C", "--work-tree"):
            d = _path(val, d)
        elif name == "--git-dir":
            d = os.path.dirname(_path(val, d))
        i += 1
    return (d, words[i], words[i + 1:]) if i < len(words) else None


def _option_values(args: list[str], names: tuple[str, ...]) -> list[str]:
    """The values of the options ``names`` in ``args`` (``-F x``, ``--file x``, ``--file=x``)."""
    out = []
    for i, a in enumerate(args):
        name, eq, val = a.partition("=")
        if name in names:
            out.append(val if eq else (args[i + 1] if i + 1 < len(args) else ""))
    return out


# --- production checkouts ----------------------------------------------------------------------------------------

def production_roots() -> list[str]:
    """Every project's production checkouts in the registry, as absolute paths."""
    return [os.path.abspath(str(p)) for proj in projects.guarded() for p in proj.production]


def in_production(path: str, roots: list[str]) -> str | None:
    """The production checkout that holds ``path``, unless a worktree or repo nested in it (a .git between) does."""
    p = os.path.normcase(os.path.abspath(path))
    for root in roots:
        r = os.path.normcase(root)
        if p != r and not p.startswith(r.rstrip("\\/") + os.sep):
            continue
        d = p
        while len(d) > len(r):
            if os.path.exists(os.path.join(d, ".git")):
                break
            d = os.path.dirname(d)
        else:
            return root
    return None


def _changes(sub: str, args: list[str]) -> bool:
    if sub not in CHANGING or "-h" in args or "--help" in args:
        return False
    if sub == "pull":
        return "--ff-only" not in args
    if sub == "stash":
        return args[:1] not in (["list"], ["show"])
    return True


def check_production(tool: str, inp: dict, cmds: list[tuple[list[str], str]], cwd: str) -> str | None:
    fix = "work in a worktree, merge by PR, then git pull --ff-only there"
    if tool in EDIT_TOOLS:
        target = inp.get(EDIT_TOOLS[tool]) or ""
        opened = tool_path(target, cwd)   # as Claude Code opens it (a /c/ path, spaces around it, ~)
        root = opened and in_production(os.path.abspath(opened), production_roots())   # literal: no $VAR
        return f"{tool} refused: {target} is in the production checkout {root}; {fix}" if root else None
    roots = None
    for words, d in cmds:
        prog = _prog(words[0])
        if prog == "git":
            parts = git_parts(words, d)
            if not parts or not _changes(parts[1], parts[2]):
                continue
            d, what = parts[0], f"git {parts[1]}"
        elif prog == "gh" and words[1:3] == ["pr", "checkout"]:
            what = "gh pr checkout"
        else:
            continue
        roots = production_roots() if roots is None else roots
        root = in_production(d, roots)
        if root:
            return f"{what} refused in the production checkout {root}: {fix}"
    return None


# --- shell writes into production checkouts ----------------------------------------------------------------------

DISCARD = {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty", "nul", "nul:", "$null", "-"}
# Programs that write the files they name: name -> (which positionals are targets, short options that take a value,
# long options that take a value, options whose value is a target). all: every positional; last: the destination;
# after1: all but the first (chmod's mode); none: only the target options.
_T = ("-t", "--target-directory")
WRITERS = {
    "rm": ("all", "", (), ()), "rmdir": ("all", "", (), ()), "unlink": ("all", "", (), ()),
    "shred": ("all", "nsu", ("iterations", "size", "random-source"), ()), "tee": ("all", "", ("output-error",), ()),
    "touch": ("all", "dtr", ("date", "reference"), ()), "mkdir": ("all", "m", ("mode", "context"), ()),
    "truncate": ("all", "sr", ("size", "reference"), ()), "mv": ("all", "St", ("suffix", "target-directory"), _T),
    "cp": ("last", "St", ("suffix", "target-directory"), _T), "ln": ("last", "St", ("suffix", "target-directory"), _T),
    "install": ("last", "gmoSt", ("group", "mode", "owner", "suffix", "target-directory", "strip-program"), _T),
    "rsync": ("last", "efT", ("rsh", "filter", "exclude", "include", "exclude-from", "include-from", "files-from",
                              "temp-dir", "rsync-path", "chmod", "chown", "log-file"), ()),
    "scp": ("last", "cFiJlPSoD", (), ()), "chmod": ("after1", "", ("reference",), ()),
    "chown": ("after1", "", ("reference", "from"), ()), "chgrp": ("after1", "", ("reference",), ()),
    "sort": ("none", "kStTo", ("key", "buffer-size", "field-separator", "temporary-directory", "output",
                               "files0-from"), ("-o", "--output")),
    "curl": ("none", "oDcK", ("output", "dump-header", "cookie-jar", "output-dir", "config"),
             ("-o", "--output", "-D", "--dump-header", "-c", "--cookie-jar", "--output-dir")),
}
# In place (sed -i, perl -i, awk -i inplace) or writing into a folder (tar x, unzip, patch, wget): read in writes().
SPECIAL = {"sed", "perl", "ruby", "awk", "gawk", "dd", "tar", "bsdtar", "unzip", "patch", "wget", "find"}
# PowerShell cmdlets that write: name -> (positions that are targets, target parameters, whether a call with no target
# writes in the current folder: pipeline input, New-Item -Name). A position counts positionals, a comma list as one.
_PATH = ("path", "literalpath", "pspath", "lp")
PS_WRITERS = {
    "set-content": ((0,), _PATH, True), "add-content": ((0,), _PATH, True), "clear-content": ((0,), _PATH, True),
    "out-file": ((0,), ("filepath", "literalpath", "path", "lp", "pspath"), False),
    "tee-object": ((0,), ("filepath", "literalpath", "lp", "pspath"), False),
    "export-csv": ((0,), _PATH, False), "export-clixml": ((0,), _PATH, False), "new-item": ((0,), _PATH, True),
    "remove-item": ((0,), _PATH, True), "rename-item": ((0,), _PATH, True), "copy-item": ((1,), ("destination",), True),
    "move-item": ((0, 1), _PATH + ("destination",), True),
    "start-transcript": ((0,), _PATH + ("outputdirectory",), False),
    "expand-archive": ((1,), ("destinationpath",), True), "compress-archive": ((1,), ("destinationpath",), False),
    "invoke-webrequest": ((), ("outfile",), False), "invoke-restmethod": ((), ("outfile",), False),
}
PS_ALIASES = {"sc": "set-content", "ac": "add-content", "clc": "clear-content", "tee": "tee-object",
              "epcsv": "export-csv", "ni": "new-item", "mkdir": "new-item", "md": "new-item", "ri": "remove-item",
              "rm": "remove-item", "rmdir": "remove-item", "rd": "remove-item", "del": "remove-item",
              "erase": "remove-item", "rni": "rename-item", "ren": "rename-item", "cpi": "copy-item",
              "cp": "copy-item", "copy": "copy-item", "mi": "move-item", "mv": "move-item", "move": "move-item",
              "iwr": "invoke-webrequest", "curl": "invoke-webrequest", "wget": "invoke-webrequest",
              "irm": "invoke-restmethod"}
# Parameters that take a value, so that the value is not read as a position (the common ones and their aliases).
PS_VALUES = _PATH + ("filepath", "destination", "destinationpath", "outfile", "outputdirectory", "value", "encoding",
                     "itemtype", "type", "filter", "include", "exclude", "credential", "stream", "delimiter", "width",
                     "inputobject", "name", "newname", "target", "uri", "method", "headers", "body", "contenttype",
                     "useragent", "compressionlevel", "variable", "erroraction", "ea", "warningaction", "wa",
                     "informationaction", "infa", "errorvariable", "ev", "warningvariable", "wv", "outvariable", "ov",
                     "outbuffer", "ob", "pipelinevariable", "pv")
DOTNET = lazyre.compile(r"^\[(?:system\.)?io\.(?:file|directory)\]::(?:write|append|create|delete|move|copy|replace|open)",
                        re.I)
# cmd.exe's commands (cmd /c), options /x: name -> which positionals are targets.
CMD_WRITERS = {"del": "all", "erase": "all", "rd": "all", "rmdir": "all", "md": "all", "mkdir": "all", "move": "all",
               "ren": "first", "rename": "first", "mklink": "first", "copy": "last", "xcopy": "last",
               "robocopy": "second"}
SHELLS = {"bash": "bash", "sh": "bash", "zsh": "bash", "dash": "bash", "ksh": "bash", "pwsh": "ps",
          "powershell": "ps", "cmd": "cmd"}
# Wrappers before the program they run, with their short options that take a value.
WRAPPERS = {"env": "uCS", "nohup": "", "nice": "n", "time": "", "command": "", "exec": "a", "builtin": "",
            "sudo": "ugCDhpr", "timeout": "sk", "stdbuf": "ioe", "xargs": "IiadEeLlnPs", "gsudo": "udn", "doas": "uC",
            "pkexec": "", "setsid": "", "unbuffer": "", "ionice": "cnpt"}
# The shell's reserved words that open a command: what follows them runs (bash: if true; then git push...; fi).
RESERVED = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "(", "time", "coproc"}
# What follows a reserved word before the command it runs: time's -p and --; coproc's NAME before a compound command.
COMPOUND = {"{", "(", "((", "[[", "if", "for", "while", "until", "case", "select"}
WRAPPER_LONGS = {"sudo": ("user", "group", "host", "prompt", "close-from", "chdir", "role", "type", "other-user",
                          "command-timeout"),
                 "env": ("unset", "chdir"), "nice": ("adjustment",), "timeout": ("signal", "kill-after"),
                 "stdbuf": ("input", "output", "error"), "gsudo": ("user", "integrity", "directory"),
                 "pkexec": ("user",), "xargs": ("arg-file", "delimiter", "eof", "replace", "max-lines", "max-args",
                                                "max-procs", "max-chars", "process-slot-var")}
# Inline code: interpreter -> (its code options, its options that take a value, the calls that write a file: (call,
# where the target is, which argument is the mode that must write)). The target is an argument's index, all of them,
# the receiver (self: Path(...).write_text) or any path in the code (code: perl, ruby).
_P = r"(?:Sync)?\s*\("
INLINE = {
    "python": ("c", "XWm", [
        (r"(?<![\w.])open\s*\(|\b(?:io|codecs|gzip|bz2|lzma)\.open\s*\(", 0, 1), (r"\.open\s*\(", "self", 0),
        (r"\.(?:write_text|write_bytes|touch|unlink|rmdir|mkdir|symlink_to|hardlink_to)\s*\(", "self", None),
        (r"\.to_(?:csv|parquet|feather|excel|pickle|hdf|stata|orc|json)\s*\(|\.save\w*\s*\(", 0, None),
        (r"\bos\.(?:remove|unlink|rmdir|removedirs|mkdir|makedirs|truncate)\s*\(|\bshutil\.(?:rmtree|make_archive)"
         r"\s*\(", 0, None),
        (r"\bos\.(?:rename|replace|renames)\s*\(|\bshutil\.move\s*\(", "all", None),
        (r"\bos\.(?:symlink|link)\s*\(|\bshutil\.(?:copy\w*|unpack_archive)\s*\(", 1, None)]),
    "node": ("ep", "r", [
        (r"\b(?:writeFile|appendFile|createWriteStream|truncate|unlink|rm|rmdir|mkdir)" + _P, 0, None),
        (r"\brename" + _P, "all", None), (r"\b(?:copyFile|cp|symlink|link)" + _P, 1, None),
        (r"\bopen" + _P, 0, 1)]),
    "perl": ("eE", "IMm", [
        (r"\bopen\b[^;\n]*?['\"]\s*\+?[>|]|\b(?:unlink|rename|mkdir|rmdir|truncate|utime|chmod|symlink)\b", "code",
         None)]),
    "ruby": ("e", "IrC", [
        (r"\b(?:File|IO)\.(?:write|delete|unlink|rename|symlink|truncate|chmod)\b|\bFileUtils\.|\bDir\.(?:mkdir|rmdir"
         r"|delete|unlink)\b|\bopen\s*\([^;\n]*?['\"][wa]\+?['\"]", "code", None)]),
}
WRITE_MODE = lazyre.compile(r"^[rbtUwaxs+]*[wax+][rbtUwaxs+]*$")
LITERAL = lazyre.compile(r"(?:\b[rRbBuUfF]{1,2})?(['\"])((?:\\.|(?!\1)[^\\])*)\1")
PATH_LIKE = lazyre.compile(r"[\\/]|^\.\.?$|\.\w{1,10}$")


class Unresolved(str):
    """The folder a write is judged in when its target cannot be read from the command (``what``: $(...), an unset
    variable, a cmdlet's pipeline input, a path inline code computes)."""

    def __new__(cls, folder: str, what: str):
        self = super().__new__(cls, os.path.abspath(folder))
        self.what = what
        return self


def _targets(names, cwd: str) -> list[str]:
    """``names`` as absolute paths from ``cwd``, without the discarded outputs (/dev/null, NUL, $null, -); one that
    cannot be resolved is the folder of its static part (/tmp for /tmp/$D), else ``cwd``, as Unresolved."""
    out = []
    for n in names:
        if n and n.lower() not in DISCARD:
            static = os.path.dirname(re.split(r"[$`]", n, maxsplit=1)[0])
            out.append(_path(n, cwd) if _expand(n, {}) is not None else
                       Unresolved(_path(static, cwd) if static else cwd, "$(...)" if n == "$" else n))
    return out


def _getopt(args: list[str], values: str = "", longs=(), optional: str = ""):
    """(positionals, [(option, value)]) of ``args`` read like getopt: a short option of ``values`` takes the rest of
    its cluster or the next word, one of ``optional`` only the rest of its cluster (sed -i.bak), a long option of
    ``longs`` its =value or the next word; -- ends the options."""
    pos, opts, i = [], [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            pos += args[i + 1:]
            break
        if a.startswith("--"):
            name, eq, val = a.partition("=")
            if not eq and name[2:] in longs and i + 1 < len(args):
                i, val = i + 1, args[i + 1]
            opts.append((name, val))
        elif a.startswith("-") and len(a) > 1:
            for k in range(1, len(a)):
                if a[k] in values + optional:
                    val = a[k + 1:]
                    if not val and a[k] in values and i + 1 < len(args):
                        i, val = i + 1, args[i + 1]
                    opts.append(("-" + a[k], val))
                    break
                opts.append(("-" + a[k], ""))
        else:
            pos.append(a)
        i += 1
    return pos, opts


# The wrappers' option that names the folder their program runs in, short and long
WRAPPER_FOLDER = {"env": ("C", "chdir"), "sudo": ("D", "chdir"), "gsudo": ("", "directory")}


def _unwrap(words: list[str], folders: list[str] | None = None) -> list[str]:
    """``words`` from the program a wrapper runs (env X=1, nohup, nice -n 5, timeout 10, xargs), with a "." for the
    arguments xargs adds from its input, which are relative to the folder. ``folders`` receives the folders the wrappers
    say it runs in (WRAPPER_FOLDER), outermost first."""
    def folder(option: str, value: str) -> None:
        if folders is not None and value and option and option in WRAPPER_FOLDER.get(w, ()):
            folders.append(value)

    stdin = False
    while words and (words[0] in RESERVED or _prog(words[0]) in WRAPPERS):
        if words[0] in RESERVED:   # if, then, do, !, {: the command that follows runs (review of the floor, round 5)
            word, words = words[0], words[1:]
            if word == "time":   # time -p CMD, time -- CMD (round 6: -p was read as the program)
                while words and words[0] in ("-p", "--"):
                    words = words[1:]
            elif word == "coproc" and len(words) > 1 and words[1] in COMPOUND and re.fullmatch(r"\w+", words[0]):
                words = words[1:]   # coproc NAME { ...; }: the name is no command
            continue
        w = _prog(words[0])
        i = 1
        while i < len(words) and (words[i].startswith("-") or (w == "env" and ASSIGN.match(words[i]))):
            a = words[i]
            if a.startswith("--"):   # --user root (sudo), --signal KILL (timeout); --opt=value is one word
                name, sep, value = a[2:].partition("=")
                folder(name, value if sep else "".join(words[i + 1:i + 2]))
                i += 2 if not sep and name in WRAPPER_LONGS.get(w, ()) else 1
            elif a.startswith("-") and len(a) > 1:   # -u root, -uroot, -iu root: a value option ends its cluster
                k = next((j for j in range(1, len(a)) if a[j] in WRAPPERS[w]), None)
                if k is not None:
                    folder(a[k], a[k + 1:] or "".join(words[i + 1:i + 2]))
                i += 2 if k == len(a) - 1 else 1
            else:
                i += 1
        stdin = stdin or (w == "xargs" and not any(a.startswith(("-I", "-i", "--replace")) for a in words[1:i]))
        words = words[i + (w == "timeout"):]
    return words + ["."] if words and stdin else words


def _ps_targets(name: str, args: list[str], cwd: str) -> list[str]:
    """The paths a PowerShell cmdlet of PS_WRITERS writes: its target parameters and positions (abbreviated parameter
    names and -Name:value read as PowerShell does); none under -WhatIf."""
    slots, params, here = PS_WRITERS[name]
    groups, named, i = [], [], 0
    while i < len(args):
        a = args[i]
        if a.startswith("-") and len(a) > 1 and not a[1].isdigit():
            p, colon, val = a[1:].lower().partition(":")
            if p == "whatif":
                return []
            target = any(t.startswith(p) for t in params)
            if (target or any(t.startswith(p) for t in PS_VALUES)) and not colon and i + 1 < len(args):
                i, val = i + 1, args[i + 1]
            if target:
                named.append(val)
        elif groups and (groups[-1][-1].endswith(",") or a.startswith(",")):
            groups[-1].append(a)
        else:
            groups.append([a])
        i += 1
    names = named + [x for k in slots if k < len(groups) for w in groups[k] for x in w.split(",")]
    return _targets([x.strip() for x in names], cwd) or ([Unresolved(cwd, "its input")] if here else [])


def _inline(args: list[str], code: str, values: str) -> list[str]:
    """The words from an interpreter's inline code on (python -c CODE ARGS, node -e), or [] when it runs a script."""
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("--eval", "--print") or a.startswith(("--eval=", "--print=")):
            return ([a.partition("=")[2]] if "=" in a else []) + args[i + 1:]
        if not a.startswith("-") or a == "-":
            return []
        for k in range(1, len(a) if not a.startswith("--") else 0):
            if a[k] in code:
                return ([a[k + 1:]] if a[k + 1:] else []) + args[i + 1:]
            if a[k] in values:
                i += k + 1 == len(a)
                break
        i += 1
    return []


def _args(code: str, i: int) -> list[str]:
    """The arguments of the call whose ( is at ``i`` in ``code``, split on its top-level commas."""
    out, depth, start, quote, j = [], 0, i + 1, "", i
    while j < len(code):
        ch = code[j]
        if quote:
            j += ch == "\\"
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if not depth:
                out.append(code[start:j])
                break
        elif ch == "," and depth == 1:
            out.append(code[start:j])
            start = j + 1
        j += 1
    return [a.strip() for a in out if a.strip()]


def _receiver(code: str, i: int) -> str:
    """The expression before the method call whose . is at ``i``: names, dots and bracketed parts."""
    j, depth = i, 0
    while j > 0:
        ch = code[j - 1]
        if ch in ")]":
            depth += 1
        elif ch in "([" and depth:
            depth -= 1
        elif not depth and not (ch.isalnum() or ch in "_."):
            break
        j -= 1
    return code[j:i]


def _paths_of(expr: str, code: str, argv: list[str], depth: int = 2) -> list[str]:
    """The path-like string literals and arguments (sys.argv[1], process.argv[1]) of ``expr``, and those of what the
    names in it are assigned in ``code`` (two levels)."""
    names = [m[2].replace("\\\\", "\\") for m in LITERAL.finditer(expr)]
    names += [argv[int(k) - 1] for k in re.findall(r"\b(?:sys|process)\.argv\[(\d+)\]", expr)
              if 0 < int(k) <= len(argv)]
    for ident in set(re.findall(r"\b[A-Za-z_]\w*", LITERAL.sub("", expr))) if depth else ():
        m = re.search(rf"(?:^|[;\n(])\s*{ident}\s*:?=(?!=)\s*([^;\n]*)", code)
        names += _paths_of(m[1], code, argv, depth - 1) if m else []
    return [n for n in names if PATH_LIKE.search(n) and "://" not in n]


def _code_targets(prog: str, words: list[str], cwd: str) -> list[str]:
    """The paths inline code writes (``words``: the code, then its arguments): each writing call's target, read from
    its literals and the assignments of its names; a target it computes otherwise is the folder, as Unresolved."""
    code, found, unknown = words[0], [], False
    for call, where, mode in INLINE[prog][2]:
        for m in re.finditer(call, code):
            if where == "code":
                found += [n for n in [x[2] for x in LITERAL.finditer(code)] + words[1:] if PATH_LIKE.search(n)]
                unknown = unknown or not found
                continue
            args = _args(code, m.end() - 1)
            if mode is not None and not any(WRITE_MODE.match(lit[2]) for k, a in enumerate(args)
                                            if k == mode or a.startswith("mode=") for lit in LITERAL.finditer(a)):
                continue
            if where == "self":
                recv = _receiver(code, m.start())
                exprs = [] if recv in ("os", "shutil", "os.path") else [recv]
            else:
                exprs = args if where == "all" else args[where:where + 1]
            for e in exprs:
                paths = _paths_of(e, code, words[1:])
                found += paths
                unknown = unknown or not paths
    return _targets(found, cwd) + ([Unresolved(cwd, "a path the code computes")] if unknown else [])


def _pwsh_command(args: list[str], cwd: str) -> tuple[str | None, str]:
    """(the command, its folder) that pwsh or powershell runs from its arguments: -Command, -EncodedCommand or the
    first positional; None for -File or a .ps1 script, "" when an encoded command cannot be read."""
    i = 0
    while i < len(args):
        a, low = args[i], args[i].lower()
        p = low[1:].partition(":")[0]
        if not low.startswith(("-", "/")):
            return (None if low.endswith(".ps1") else " ".join(args[i:])), cwd
        if p and "command".startswith(p) and p[0] == "c":
            return " ".join(args[i + 1:]) or None, cwd
        if p in ("e", "ec", "en", "enc") or (len(p) > 2 and "encodedcommand".startswith(p)):
            try:
                import base64
                return base64.b64decode(args[i + 1]).decode("utf-16-le"), cwd
            except (IndexError, ValueError):
                return "", cwd
        if p and "file".startswith(p):
            return None, cwd
        if p in ("wd", "workingdirectory") and i + 1 < len(args):
            cwd = _path(args[i + 1], cwd)
        if p in _PWSH_VALUES:
            i += 1
        i += 1
    return None, cwd


_PWSH_VALUES = ("ex", "ep", "executionpolicy", "w", "windowstyle", "o", "of", "outputformat", "if", "inputformat", "wd",
                "workingdirectory", "config", "configurationname", "settingsfile")


def _pwsh_file(args: list[str]) -> list[str] | None:
    """The script and its arguments that pwsh or powershell runs (-File X ..., or a first positional .ps1)."""
    i = 0
    while i < len(args):
        low = args[i].lower()
        p = low[1:].partition(":")[0]
        if not low.startswith(("-", "/")):
            return args[i:] if low.endswith(".ps1") else None
        if p and "file".startswith(p):
            return args[i + 1:] or None
        if p and (("command".startswith(p) and p[0] == "c") or "encodedcommand".startswith(p)):
            return None
        i += 1 + (p in _PWSH_VALUES)
    return None


def writes(words: list[str], cwd: str, shell: str = "bash"):
    """(what, path) for each file or folder the simple command ``words`` writes as far as its text tells: a
    redirection, the programs and cmdlets of WRITERS, SPECIAL, PS_WRITERS and CMD_WRITERS, inline code that writes
    (python -c, node -e, perl -e) and, read again, the commands of bash -c, pwsh -Command and cmd /c. ``shell`` is
    bash, ps or cmd, the shell that reads ``words``. What a script or a program writes by itself is not seen."""
    if words[0].startswith(REDIRECT):
        yield from ((f"redirection {words[0][1:]}", p) for p in _targets(words[1:2], cwd))
        return
    words = _unwrap(words)
    if not words:
        return
    name, args = re.split(r"[\\/]", words[0])[-1], words[1:]
    prog = _prog(name)
    prog = "python" if re.fullmatch(r"python[\d.]*w?|py", prog) else prog
    if shell == "ps" and PS_ALIASES.get(prog, prog) in PS_WRITERS:
        yield from ((name, p) for p in _ps_targets(PS_ALIASES.get(prog, prog), args, cwd))
    elif shell == "cmd" and prog in CMD_WRITERS:
        pos, kind = [a for a in args if not CMD_OPTION.fullmatch(a)], CMD_WRITERS[prog]
        names = {"all": pos, "first": pos[:1], "second": pos[1:2], "last": pos[-1:] if len(pos) > 1 else ["."]}[kind]
        yield from ((name, p) for p in _targets(names, cwd))
    elif prog in WRITERS:
        kind, values, longs, target_opts = WRITERS[prog]
        pos, opts = _getopt(args, values, longs)
        named = [v for o, v in opts if o in target_opts]
        last = pos[-1:] if len(pos) > 1 else ["."] if pos else []
        names = {"all": pos, "last": last, "after1": pos[1:], "none": []}[kind]
        names = named + (names if kind == "all" or not named else [])
        if prog == "curl" and any(o in ("-O", "--remote-name", "--remote-name-all") for o, _ in opts):
            names += [v for o, v in opts if o == "--output-dir"] or ["."]
        yield from ((name, p) for p in _targets(names, cwd))
    elif prog in ("sed", "perl", "ruby"):
        values, longs = ("efl", ("expression", "file", "line-length")) if prog == "sed" else ("eEIMmrC", ())
        pos, opts = _getopt(args, values, longs, optional="i" if prog == "sed" else "i0lx")
        given = ("-e", "-f", "--expression", "--file") if prog == "sed" else ("-e", "-E")
        scripts = [o for o, _ in opts if o in given]
        if any(o in ("-i", "--in-place") for o, _ in opts):
            yield from ((f"{name} -i", p) for p in _targets(pos if scripts else pos[1:], cwd))
        if prog != "sed":
            code = [v for o, v in opts if o in ("-e", "-E")]
            if code:
                yield from ((f"{name} -e", p) for p in _code_targets(prog, ["\n".join(code)] + pos, cwd))
    elif prog in ("awk", "gawk"):
        pos, opts = _getopt(args, "fvFiE", ("file", "assign", "field-separator", "include"))
        if any(o in ("-i", "--include") and v == "inplace" for o, v in opts):
            program = any(o in ("-f", "--file") for o, _ in opts)
            yield from ((f"{name} -i inplace", p) for p in _targets(pos if program else pos[1:], cwd))
    elif prog == "dd":
        yield from ((name, p) for p in _targets([a[3:] for a in args if a.startswith("of=")], cwd))
    elif prog in ("tar", "bsdtar"):
        first = ["-" + args[0]] if args and not args[0].startswith("-") else args[:1]
        pos, opts = _getopt(first + args[1:], "fCbHKLNTVXg", ("file", "directory", "files-from", "exclude-from"))
        given = {o for o, _ in opts}
        if given & {"-x", "--extract", "--get"}:
            yield from ((name, p) for p in _targets([v for o, v in opts if o in ("-C", "--directory")] or ["."], cwd))
        elif given & {"-c", "-r", "-u", "-A", "--create", "--append", "--update", "--delete", "--concatenate"}:
            yield from ((name, p) for p in _targets([v for o, v in opts if o in ("-f", "--file")], cwd))
    elif prog == "unzip":
        pos, opts = _getopt(args, "dP")
        if not {o for o, _ in opts} & {"-l", "-t", "-v", "-p", "-Z", "-z"}:
            yield from ((name, p) for p in _targets([v for o, v in opts if o == "-d"] or ["."], cwd))
    elif prog == "patch":
        pos, opts = _getopt(args, "dorBpiDFzVYg", ("directory", "output", "reject-file", "input", "strip", "prefix",
                                                   "ifdef", "fuzz", "suffix", "version-control"))
        if "--dry-run" not in {o for o, _ in opts}:
            names = [v for o, v in opts if o in ("-o", "--output", "-r", "--reject-file")]
            yield from ((name, p) for p in _targets(names + ([v for o, v in opts if o in ("-d", "--directory")]
                                                              or ["."]), cwd))
    elif prog == "wget":
        pos, opts = _getopt(args, "OPoaeiBtTwQUlADRIX", ("output-document", "directory-prefix", "output-file",
                                                           "append-output", "execute", "input-file"))
        if "--spider" not in {o for o, _ in opts}:
            out = [v for o, v in opts if o in ("-O", "--output-document")]
            dirs = [v for o, v in opts if o in ("-P", "--directory-prefix")]
            logs = [v for o, v in opts if o in ("-o", "--output-file", "-a", "--append-output")]
            yield from ((name, p) for p in _targets(out + logs + ([] if out else dirs or ["."]), cwd))
    elif prog == "find":
        k = next((i for i, a in enumerate(args) if a[:1] in "-(!"), len(args))
        starts, expr = args[:k] or ["."], args[k:]
        if "-delete" in expr:
            yield from (("find -delete", p) for p in _targets(starts, cwd))
        for i, a in enumerate(expr):
            if a in ("-exec", "-execdir", "-ok", "-okdir"):
                end = next((j for j in range(i + 1, len(expr)) if expr[j] in (";", "+")), len(expr))
                for s in starts:
                    sub = [s if w == "{}" else w for w in expr[i + 1:end]]
                    yield from ((f"find {a} {what}", p) for what, p in (writes(sub, cwd, shell) if sub else ()))
    elif prog in INLINE:
        code = _inline(args, *INLINE[prog][:2])
        if code:
            yield from ((f"{name} {'-c' if prog == 'python' else '-e'}", p) for p in _code_targets(prog, code, cwd))
    elif (nested := _nested(prog, args, cwd, shell)) is not None:
        inner, sub, cwd = nested
        if not inner:
            yield f"{name} -EncodedCommand", Unresolved(cwd, "its encoded command")
        else:
            yield from ((f"{name}: {what}", p) for what, p in shell_writes(calls(inner, cwd, sub != "bash"), sub))


def _nested(prog: str, args: list[str], cwd: str, shell: str):
    """(the command a shell runs from its arguments, the shell that reads it: bash, ps or cmd, its folder) for bash -c,
    pwsh -Command and -EncodedCommand ("" when it cannot be read), cmd /c and iex; None for another program, a script
    (-File) or no command. bash -c's command is its first operand, read past the options' values by _bash_words (bash
    -euo pipefail -c CMD, bash -co pipefail CMD, bash --rcfile FILE -c CMD)."""
    if not (prog in SHELLS or (shell == "ps" and prog in ("iex", "invoke-expression"))):
        return None
    inner, sub = None, SHELLS.get(prog, "ps")
    if sub == "bash":
        opts, pos = _bash_words(args)   # the option values skipped as bash reads them: -euo pipefail, --rcfile FILE
        pos = pos[1:] if pos[:1] == ["-"] else pos   # bash -c - CMD: a lone - ends the options, like --
        inner = (pos[0] or None) if pos and _bash_short(opts, "c") else None
    elif sub == "cmd":
        k = next((i for i, a in enumerate(args) if a.lower().lstrip("/") in ("c", "k")), None)
        inner = None if k is None else " ".join(args[k + 1:]) or None
        inner = re.sub(r"\^(.)", r"\1", inner) if inner else inner   # cmd's escape: mk^link is mklink
    elif prog in ("iex", "invoke-expression"):
        inner = " ".join(a for a in args if not a.lower().startswith("-c")) or None
    else:
        inner, cwd = _pwsh_command(args, cwd)
    return None if inner is None else (inner, sub, cwd)


def shell_writes(cmds: list[tuple[list[str], str]], shell: str = "bash"):
    """(what, path) for each write of the calls ``cmds`` (see writes()), PowerShell's [IO.File]::Write...(path, ...)
    included: its path is in the call after it, the arguments between its parentheses."""
    for k, (words, d) in enumerate(cmds):
        if shell != "bash" and DOTNET.match(words[0]):
            args = cmds[k + 1][0] if k + 1 < len(cmds) else []
            names = [x.strip() for a in args for x in a.split(",") if PATH_LIKE.search(x.strip())]
            yield from ((words[0], p) for p in _targets(names, d) or [os.path.abspath(d)])
        else:
            yield from writes(words, d, shell)


def check_shell_writes(cmds: list[tuple[list[str], str]], powershell: bool = False) -> str | None:
    roots = None
    for what, target in shell_writes(cmds, "ps" if powershell else "bash"):
        roots = production_roots() if roots is None else roots
        root = in_production(target, roots)
        if root:
            if isinstance(target, Unresolved):
                target = f"{target.what} (read as its folder {target})"
            return (f"{what} refused: it writes {target} in the production checkout {root}; write in a worktree or "
                    "outside the checkout (merge by PR, then git pull --ff-only there)")
    return None


# --- what a call runs, nested commands included --------------------------------------------------------------------

SSH_VALUES = "BbcDEeFIiJLlmOoPpQRSWw"   # ssh's options that take a value; its first other word is the host
_START_VALUES = ("filepath", "argumentlist", "workingdirectory", "verb", "windowstyle", "credential", "environment",
                 "redirectstandardoutput", "redirectstandarderror", "redirectstandardinput")


def _start_process(args: list[str]) -> list[str] | None:
    """The program and arguments Start-Process launches (-FilePath, -ArgumentList as one string or a comma list)."""
    file, given, pos, i = None, [], [], 0
    while i < len(args):
        a = args[i]
        if a.startswith("-") and len(a) > 1:
            p, colon, val = a[1:].lower().partition(":")
            if any(n.startswith(p) for n in _START_VALUES) and not colon and i + 1 < len(args):
                i, val = i + 1, args[i + 1]
                while val.endswith(",") and i + 1 < len(args):
                    i, val = i + 1, val + args[i + 1]
            if "filepath".startswith(p):
                file = val
            elif "argumentlist".startswith(p):
                given.append(val)
        else:
            pos.append(a)
        i += 1
    if file is None and pos:
        file, pos = pos[0], pos[1:]
    words = [x for v in given + pos for part in v.split(",") for x in part.split()]
    return [file, *words] if file else None


def _launched(prog: str, args: list[str], shell: str) -> list[str] | None:
    """The words of the program another one launches: pwsh -File, Start-Process (saps, PowerShell's start), and the
    start of cmd and Git Bash (a "" title and its /options skipped)."""
    if prog in ("pwsh", "powershell"):
        return _pwsh_file(args)
    if prog in ("start-process", "saps") or (prog == "start" and shell == "ps"):
        return _start_process(args)
    if prog == "start":
        rest = [a for a in args if not a.startswith("/")]
        return rest[1:] if rest[:1] == [""] else rest or None
    return None


def _ssh_remote(args: list[str]) -> list[str] | None:
    """The remote command of ssh or plink: the words after the host, with the options OpenSSH also reads after the
    host (ssh build-host -t 'sudo reboot', ssh host -p 2222 cmd, ssh host -- cmd) skipped."""
    i, host = 0, None
    while i < len(args):
        a = args[i]
        if a == "--":
            i += 1
            if host is not None:
                break
        elif a.startswith("-") and len(a) > 1:
            k = next((j for j in range(1, len(a)) if a[j] in SSH_VALUES), None)
            i += 2 if k == len(a) - 1 else 1
        elif host is None:
            host, i = a, i + 1
        else:
            break
    return (args[i:] or None) if host is not None else None


# Programs that run another one: name -> (short options that take a value, long ones, positionals before it). uv run,
# poetry run and npm exec name their runner first.
LAUNCHERS = {"chroot": ("", ("userspec", "groups"), 1), "nsenter": ("tmuinpUCSGrwT", ("target",), 0),
             "wsl": ("du", ("distribution", "user", "cd"), 0), "npx": ("pc", ("package", "call"), 0),
             "uvx": ("p", ("from", "with", "python"), 0), "bunx": ("", (), 0), "pnpx": ("", (), 0),
             "uv": ("p", ("with", "python", "project", "directory", "env-file", "extra", "group", "package", "index",
                          "from"), 1),
             "poetry": ("C", ("directory",), 1), "pipx": ("", ("spec", "python"), 1), "pdm": ("p", ("project",), 1),
             "hatch": ("e", ("env",), 1), "rye": ("", (), 1),
             "npm": ("w", ("package", "call", "prefix", "workspace"), 1),
             "pnpm": ("CF", ("dir", "filter"), 1), "yarn": ("", ("cwd",), 1), "bun": ("", ("cwd",), 1),
             "corepack": ("", (), 0)}
COREPACK_RUNS = {"npm": "npm", "npx": "npx", "pnpm": "pnpm", "pnpx": "pnpx", "yarn": "yarn", "yarnpkg": "yarn"}
LAUNCH_VERBS = {"uv": {"run", "tool"}, "poetry": {"run"}, "pipx": {"run"}, "pdm": {"run"}, "hatch": {"run"},
                "rye": {"run"}, "npm": {"exec", "x"}, "pnpm": {"exec", "dlx"}, "yarn": {"dlx", "exec"},
                "bun": {"x"}}   # its global options may come before the verb: pnpm --silent dlx, npm --yes exec
SHIMMED = {"claude", "skills"}   # with LAUNCHERS, the programs whose npm Windows shims (.cmd, .ps1, .bat) _prog unwraps
STDIN_FEEDERS = {"echo", "printf", "write-output", "write-host", "echo.exe"}


def _past_options(prog: str, args: list[str], i: int) -> int:
    """The index of the first operand of ``args`` from ``i``, past the launcher's options and their values (and a --,
    or wsl's -e)."""
    shorts, longs, _ = LAUNCHERS[prog]
    while i < len(args):
        a = args[i]
        if a == "--" or (prog == "wsl" and a in ("-e", "--exec")):
            return i + 1
        if a.startswith("--"):
            i += 2 if "=" not in a and a[2:] in longs else 1
        elif a.startswith("-") and len(a) > 1:
            k = next((j for j in range(1, len(a)) if a[j] in shorts), None)
            i += 2 if k == len(a) - 1 else 1
        else:
            break
    return i


def _launcher(prog: str, args: list[str]) -> list[str] | None:
    """The words of the program a launcher of LAUNCHERS runs (wsl -e cmd, uv run cmd, npx tool, bun x tool, chroot DIR
    cmd, corepack pnpm@9 args), a verb's launcher's global options read before its verb. A global option LAUNCHERS does not list may take a
    value (npm --loglevel silent exec): a word that follows an option and is not the verb is read as its value."""
    if prog not in LAUNCHERS:
        return None
    i = 0
    if prog in LAUNCH_VERBS:
        i = _past_options(prog, args, 0)
        while 0 < i < len(args) and args[i] not in LAUNCH_VERBS[prog] and args[i - 1].startswith("-") \
                and "=" not in args[i - 1] and args[i - 1] != "--":
            i = _past_options(prog, args, i + 1)
        if i >= len(args) or args[i] not in LAUNCH_VERBS[prog]:
            return None
        i += 2 if prog == "uv" and args[i:i + 2] == ["tool", "run"] else 1
    i = _past_options(prog, args, i) + (LAUNCHERS[prog][2] if prog == "chroot" else 0)
    if prog == "corepack":   # corepack pnpm@9 dlx ...: the package manager it names, never its own verbs (enable, up)
        run = COREPACK_RUNS.get(args[i].split("@", 1)[0].lower()) if i < len(args) else None
        return [run, *args[i + 1:]] if run else None
    return args[i:] or None


def _launched_text(prog: str, args: list[str]) -> tuple[str, str] | None:
    """(the command text a program runs, the shell that reads it) for eval, su -c, runas and ansible's -a."""
    if prog == "eval" and args:
        return " ".join(args), "bash"
    if prog == "su" and "-c" in args[:-1]:
        return args[args.index("-c") + 1], "bash"
    if prog == "runas":
        pos = [a for a in args if not a.startswith("/")]
        return (pos[-1], "ps") if pos else None
    if prog == "ansible":
        mod = next((args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-m", "--module-name")), "")
        cmd = next((args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-a", "--args")), "")
        if cmd and mod.rsplit(".", 1)[-1] in ("shell", "command", "raw", "win_shell", "win_command"):
            return cmd, "ssh"
    return None


STDIN_PATHS = ("-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0")   # a script "named" that is stdin
BASH_VALUES = ("--rcfile", "--init-file")   # bash's long options that take the next word (its short ones: o, O)


def _bash_words(args: list[str]) -> tuple[list[str], list[str]]:
    """(options, operands) of a bash-family shell's ``args``: its options up to the first operand (the script, or -),
    the values of -o, +o, -O, +O, --rcfile and --init-file skipped; a short cluster takes one value word for each o
    or O it holds, wherever the letter sits (-eo pipefail, -oe pipefail, -oO pipefail extglob), as bash reads it; what
    follows the script is the script's."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return args[:i], args[i + 1:]
        if a == "-" or not a.startswith(("-", "+")):
            break
        values = int(a in BASH_VALUES) if a.startswith("--") else a.count("o") + a.count("O")
        i += 1 + values
    return args[:i], args[i:]


def _bash_short(opts: list[str], letter: str) -> bool:
    """Whether bash's short option ``letter`` (c, s) is among ``opts``, alone or in a cluster (-ec, -xs)."""
    return any(o.startswith("-") and not o.startswith("--") and letter in o[1:] for o in opts)


def _bash_reads_stdin(prog: str, args: list[str]) -> bool:
    """Whether a bash-family shell, or source and . (bash 3.2's way to run a here-string: source /dev/stdin), reads
    its commands from stdin: no script named, -, /dev/stdin or /dev/fd/0 named, or -s; never with -c. An option's
    value (bash -o pipefail, --rcfile FILE) is no script."""
    if prog in ("source", "."):
        return bool(args[:1]) and args[0] in STDIN_PATHS
    opts, pos = _bash_words(args)
    return (not pos or pos[0] in STDIN_PATHS or _bash_short(opts, "s")) and not _bash_short(opts, "c")


def _reads_stdin(prog: str, args: list[str], shell: str) -> str | None:
    """The shell that reads commands from stdin when ``prog`` is one with no command of its own (bash, bash -s, bash
    /dev/stdin, source /dev/stdin, ssh host, pwsh -Command -, cmd, iex with pipeline input), else None."""
    if prog in ("ssh", "plink"):
        remote = _ssh_remote(args)
        if remote is None:
            return "ssh" if any(not a.startswith("-") for a in args) else None
        inner = calls(" ".join(remote), ".")
        words = _unwrap(inner[0][0]) if inner else []
        return "ssh" if words and _reads_stdin(_prog(words[0]), words[1:], "ssh") else None
    if prog in ("iex", "invoke-expression") and shell == "ps":
        return "ps" if not [a for a in args if not a.lower().startswith("-c")] else None
    sub = SHELLS.get(prog)
    if sub == "bash" or (prog in ("source", ".") and shell != "ps"):
        return "bash" if _bash_reads_stdin(prog, args) else None
    if sub == "ps":
        low = [a.lower() for a in args]
        if any(a in ("-command", "-c", "-file", "-f") and low[i + 1:i + 2] == ["-"] for i, a in enumerate(low)):
            return "ps"
        if _pwsh_file(args) or _pwsh_command(args, ".")[0] is not None:
            return None
        return "ps"
    if sub == "cmd":
        return None if any(a.lower().lstrip("/") in ("c", "k") for a in args) else "ps"
    return None


def _heredocs(command: str) -> list[str]:
    """The bodies of the bash heredocs of ``command`` (segments drops them)."""
    out = []
    for m in re.finditer(r"<<-?\s*(['\"]?)([\w.\-]+)\1[^\n]*\n", command):
        end = re.compile(r"^[ \t]*" + re.escape(m[2]) + r"[ \t]*\r?$", re.M).search(command, m.end())
        out.append(command[m.end():end.start() if end else len(command)])
    return out


def _start_folder(args: list[str], d: str) -> str:
    """The folder Start-Process runs its program in (-WorkingDirectory DIR, its name shortened or not), else ``d``."""
    for i, a in enumerate(args):
        name, sep, value = a.partition(":")
        if len(name) > 1 and "-workingdirectory".startswith(name.lower()):
            value = value if sep else "".join(args[i + 1:i + 2])
            return _path(value, d) if value else d
    return d


# Programs that run their command on another machine: its folders and repos are not this one's (actions, ``here``).
ELSEWHERE = ("ssh", "plink", "ansible")


def actions(cmds: list[tuple[list[str], str]], shell: str = "bash", top=None, depth: int = 0, command: str = "",
            here: bool = False):
    """(words, folder, shell, top) for each simple command of ``cmds`` and each one it runs in turn: past a wrapper
    (sudo, env, nohup, timeout, xargs, gsudo, doas) and a launcher (wsl, chroot, nsenter, uv run, npx, eval, su -c,
    runas, ansible -a), PowerShell's . and &, inside bash -c, pwsh -Command, -EncodedCommand and -File, cmd /c, iex,
    Start-Process, start, ssh's remote command (shell "ssh", read as bash), and, given the call's whole ``command``,
    what it feeds a shell that reads stdin (a heredoc, a here-string, echo's words, a lone PowerShell string piped to
    iex). ``top`` is the (words, folder) of the outermost command that holds it: what the owner would run. ``here``:
    only what runs on this machine (nothing sent through ssh or ansible, whatever shell it nests there), each in the
    folder its wrappers or Start-Process name (env -C, sudo -D, -WorkingDirectory)."""
    readers = []
    for words, d in cmds:
        if words[0].startswith(REDIRECT):
            continue
        t = top or (words, d)
        folders: list[str] = []
        words = _unwrap(words, folders)
        for folder in folders if here else ():
            d = _path(folder, d)
        while words and words[0] in (".", "&"):
            words = words[1:]
        if not words:
            continue
        yield words, d, shell, t
        prog, args = _prog(words[0]), words[1:]
        if depth > 4 or (here and prog in ELSEWHERE):
            continue
        nested = _nested(prog, args, d, "bash" if shell == "ssh" else shell)
        if nested and nested[0]:
            inner, sub, folder = nested
            yield from actions(calls(inner, folder, sub != "bash"), sub, t, depth + 1, here=here)
        elif run := _launched(prog, args, shell) or _launcher(prog, args):
            at = _start_folder(args, d) if here and prog in ("start-process", "saps", "start") else d
            yield from actions([(run, at)], shell, t, depth + 1, here=here)
        elif text := _launched_text(prog, args):
            yield from actions(calls(text[0], d, text[1] == "ps"), text[1], t, depth + 1, here=here)
        elif prog in ("ssh", "plink") and (remote := _ssh_remote(args)):
            yield from actions(calls(" ".join(remote), d), "ssh", t, depth + 1)
        if "<<<" in args:   # bash <<< 'cmd': the here-string is stdin, not an argument
            k = args.index("<<<")
            args = args[:k] + args[k + 2:]
        reader = _reads_stdin(prog, args, "ssh" if shell == "ssh" else shell)
        if reader:
            readers.append(("ssh" if shell == "ssh" else reader, d, t))
    if not (command and readers and depth == 0):
        return
    fed = _heredocs(command)
    for words, _ in cmds:
        if "<<<" in words[:-1]:
            fed.append(words[words.index("<<<") + 1])
        if _prog(words[0]) in STDIN_FEEDERS:
            fed.append(" ".join(a for a in words[1:] if not a.startswith("-")))
        elif len(words) == 1 and re.search(r"\s", words[0]):   # "Restart-Computer -Force" | iex
            fed.append(words[0])
    for sub, d, t in readers:
        for text in fed:
            yield from actions(calls(text, d, sub == "ps"), sub, t, depth + 1, here=here)


def _has(args: list[str], *flags: str) -> bool:
    return any(a == f or a.startswith(f + "=") for a in args for f in flags)


def _first(args: list[str], values=()) -> list[str]:
    """The positionals of ``args``, the value of an option of ``values`` skipped."""
    out, i = [], 0
    while i < len(args):
        if args[i] in values:
            i += 1
        elif not args[i].startswith("-"):
            out.append(args[i])
        i += 1
    return out


def _text(words: list[str]) -> str:
    return " ".join(words)


# --- the actions only the owner takes (the never-grantable categories of permissions.yaml) --------------------------

# How the commands of each category look, by category name; a category permissions.yaml declares and no classifier
# knows (money, legal) is guarded by its deny rules alone. The list itself is brain.permissions' (NEVER, never:).
VISIBILITY = lazyre.compile(r"(?i)\bprivate[\"']?\s*[:=]\s*[\"']?\$?(?:false|0)\b|"
                            r"\bvisibility[\"']?\s*[:=]\s*[\"']?(?:public|internal)\b")
SECRETS_API = lazyre.compile(r"(?i)(?:^|/)(?:actions|dependabot|codespaces|agents)/secrets/|/environments/[^/]+/secrets/")
HTTP = {"curl", "wget", "http", "https", "xh", "iwr", "irm", "invoke-webrequest", "invoke-restmethod"}
# Programs whose arguments are text to search or print, not flags of a command that runs (grep -- --arm).
TEXT_TOOLS = {"grep", "egrep", "fgrep", "rg", "ag", "ack", "git", "findstr", "select-string", "sls", "echo", "printf",
              "write-output", "write-host", "sed", "awk", "cat", "less", "head", "tail", "brain"}
GH_API_VALUES = {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header", "--input", "-q", "--jq",
                 "-t", "--template", "--cache", "-p", "--preview", "--hostname"}
PS_OWNER = {**dict.fromkeys(("register-scheduledtask", "set-scheduledtask", "unregister-scheduledtask",
                             "enable-scheduledtask", "disable-scheduledtask", "register-scheduledjob",
                             "set-scheduledjob", "unregister-scheduledjob", "new-service", "set-service",
                             "remove-service"), "scheduled"),
            **dict.fromkeys(("set-secret", "remove-secret", "register-secretvault", "unregister-secretvault",
                             "set-secretstorepassword", "reset-secretstore", "new-storedcredential",
                             "remove-storedcredential"), "keys"),
            **dict.fromkeys(("new-localuser", "set-localuser", "remove-localuser", "rename-localuser",
                             "enable-localuser", "disable-localuser", "add-localgroupmember",
                             "remove-localgroupmember"), "accounts")}
ACCOUNT_PROGRAMS = {"useradd", "usermod", "userdel", "passwd", "chpasswd", "chage", "groupadd", "groupmod", "groupdel",
                    "gpasswd"}
# program -> (category, the first positionals that make a call one: a word, or a tuple of words)
SUBCOMMANDS = {
    "docker": [("accounts", {"login", "logout"}), ("keys", {("secret", "create"), ("secret", "rm")})],
    "npm": [("accounts", {"login", "logout", "adduser"}), ("keys", {("token", "create")})],
    "pnpm": [("accounts", {"login", "logout", "adduser"})], "yarn": [("accounts", {"login", "logout"})],
    "az": [("accounts", {"login", "logout"})],
    "gcloud": [("accounts", {("auth", "login"), ("auth", "revoke"), ("auth", "activate-service-account"),
                             ("auth", "application-default", "login"), ("auth", "application-default", "revoke")})],
    "aws": [("accounts", {"configure", ("sso", "login")})],
    "argocd": [("accounts", {"login", "relogin", "logout"}),
               ("keys", {("account", "generate-token"), ("account", "update-password"), ("account", "delete-token")})],
    "nssm": [("scheduled", {"install", "set", "remove", "reset", "edit"})],
    "launchctl": [("scheduled", {"load", "bootstrap", "enable", "submit", "unload", "bootout", "disable"})],
    "security": [("keys", {"add-generic-password", "add-internet-password", "delete-generic-password",
                           "delete-internet-password", "import", "create-keychain", "delete-keychain",
                           "set-keychain-password"})],
    "secret-tool": [("keys", {"store", "clear"})],
    "k3s": [("keys", {("token", "create"), ("token", "rotate")})],
}
# Their global options that take a value (docker -H ssh://build-host login): skipped before the subcommand.
SUB_VALUES = {"docker": ("-H", "--host", "-c", "--context", "--config", "-l", "--log-level", "--tlscacert",
                         "--tlscert", "--tlskey"),
              "gcloud": ("--project", "--account", "--configuration", "--verbosity", "--impersonate-service-account"),
              "aws": ("--profile", "--region", "--output", "--endpoint-url", "--query"),
              "az": ("--subscription", "-o", "--output", "--query"),
              "npm": ("--prefix", "--registry", "--userconfig", "-w", "--workspace"), "pnpm": ("-C", "--dir"),
              "argocd": ("--server", "--auth-token", "--config", "--context", "--grpc-web-root-path", "-H",
                         "--header")}
KEYS_API = lazyre.compile(r"(?i)(?:^|/)(?:user/(?:keys|gpg_keys|ssh_signing_keys)|repos/[^/]+/[^/]+/keys)(?:/|$)")
ACCOUNTS_API = lazyre.compile(r"(?i)/collaborators/|(?:^|/)orgs/[^/]+/(?:members|memberships|outside_collaborators)/|"
                              r"(?:^|/)user/emails")
GPG_SECRET = lazyre.compile(r"^--(?:export-secret|delete-secret|gen-key|generate-key|full-gen|full-generate|quick-gen|"
                            r"quick-generate|quick-add-key|add-key|change-passphrase|passwd)")
SYSTEMCTL_SCHEDULED = {"enable", "disable", "reenable", "link", "edit", "preset", "preset-all", "mask", "unmask",
                       "set-property", "revert", "add-wants", "add-requires"}
SC_SCHEDULED = {"create", "config", "delete", "failure", "failureflag", "sidtype", "privs", "managedaccount",
                "triggerinfo"}
RUN_KEY = lazyre.compile(r"(?i)[\\/](?:Microsoft[\\/]Windows[\\/]CurrentVersion[\\/]Run(?:Once|Services(?:Once)?)?|"
                         r"Winlogon)(?:[\\/]|$|['\"])")
# Where a written file starts something on its own, from the root of a drive (cron, systemd and init folders, launchd,
# the all-users Startup folder) or of the user's home (systemd --user, XDG autostart, LaunchAgents, Startup); a repo's
# deploy/etc/systemd/system is not one.
AUTOSTART_ROOT = lazyre.compile(r"(?i)^(?:[a-z]:)?/(?:etc/(?:cron[\w.]*|anacrontab|systemd/system|init\.d|rc\.local)|"
                                r"var/spool/cron|(?:usr/)?lib/systemd/system|library/launch(?:agents|daemons)|"
                                r"programdata/microsoft/windows/start menu/programs/startup)(?:/|$)")
AUTOSTART_HOME = lazyre.compile(r"(?i)^/(?:\.config/(?:systemd/user|autostart)|library/launchagents|"
                                r"appdata/roaming/microsoft/windows/start menu/programs/startup)(?:/|$)")
# The files that would set the guards' override for the next sessions: Claude Code's settings, shell profiles.
OVERRIDE_FILES = lazyre.compile(r"(?i)(?:^|[\\/])(?:\.claude[\\/]settings(?:\.local)?\.json|managed-settings\.json|"
                                r"\.(?:bashrc|bash_profile|bash_login|profile|zshrc|zprofile|zshenv)|"
                                r"(?:microsoft\.[\w.]+_)?profile\.ps1)$")
PERSIST_ENV = lazyre.compile(r"(?i)SetEnvironmentVariable|[\\/:]Environment\b")   # .NET's call, the registry's key
OVERRIDE_HINT = lazyre.compile(r"(?i)settings(?:\.local)?\.json|\.(?:bashrc|bash_profile|profile|zshrc|zprofile)\b|"
                               r"profile\.ps1")   # what inline code names when it writes one of OVERRIDE_FILES
INSTALL_APPLY = lazyre.compile(r"(?i)^[-–—]a(?:p(?:p(?:l(?:y)?)?)?)?(?::\$?(?:true|1))?$")   # PowerShell takes – and —
SCHEDULED_TOOL = lazyre.compile(r"^mcp__.*scheduled[-_]?tasks?__(?:create|update)_scheduled_task$")
# The desktop app's tools that change a session's Remote Control or permission mode, under any MCP prefix, and its
# settings tool for a key of either (connect_new_sessions_to_remote_control): security-settings, the owner's alone,
# but Remote Control's three exceptions (remote_control).
SESSION_SETTINGS_TOOL = lazyre.compile(r"^mcp__.+__(?:set_remote_control|set_session_permission_mode)$")
SETTINGS_TOOL = lazyre.compile(r"^mcp__.+__set_setting$")
SECURITY_KEY = lazyre.compile(r"remote[_-]?control|permission", re.I)
# The desktop app's tool that types a command into the owner's Terminal panel: judged as a shell call, PowerShell on
# Windows (the panel's shell there), else bash (an SSH host's login shell), in its cwd or the session's.
TERMINAL_TOOL = lazyre.compile(r"^mcp__.*terminal__run_in_terminal$")
# Claude Code's tool that runs a script in the background and streams its lines: in the Bash tool's shell, on Windows
# too, in the session's folder (it takes none); a call with ws in place of command opens a WebSocket and runs nothing.
MONITOR_TOOL = "Monitor"
UNLIFTED = {"security-settings"}   # the owner guard's checks BRAIN_GUARD_ALLOW cannot lift, not even with all


def _autostart(path) -> bool:
    """Whether a written ``path`` starts a program on its own (AUTOSTART_ROOT, or AUTOSTART_HOME under the home)."""
    p = str(path).replace("\\", "/")
    home = os.path.expanduser("~").replace("\\", "/").rstrip("/")
    if AUTOSTART_ROOT.match(p):
        return True
    return bool(home) and os.path.normcase(p).startswith(os.path.normcase(home + "/")) and \
        bool(AUTOSTART_HOME.match(p[len(home):]))


def owner_categories() -> dict[str, dict]:
    """The never-grantable categories, name -> {why, deny}: brain.permissions' (the engine's NEVER extended by
    permissions.yaml's never:), kept as JSON in <BRAIN_HOME>/cache/never.json while permissions.yaml and
    brain/permissions.py keep their mtime and size (PyYAML costs a hook ~25 ms, JSON ~1)."""
    from . import permissions
    f = permissions.permissions_file()
    key = [str(f)]
    for p in (f, permissions.__file__):
        try:
            st = os.stat(p) if p else None
            key += [st.st_mtime_ns, st.st_size] if st else [None, None]
        except OSError:
            key += [None, None]
    cache = paths.brain_home() / "cache" / "never.json"
    try:
        kept = json.loads(cache.read_text(encoding="utf-8"))
        if kept.get("key") == key and isinstance(kept.get("categories"), dict):
            return kept["categories"]
    except (OSError, ValueError, AttributeError):
        pass
    cats = {c.name: {"why": c.why, "deny": list(c.deny)} for c in permissions.default_categories()}
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"key": key, "categories": cats}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return cats


def _gh(args: list[str], words: list[str], command: str, cwd: str) -> tuple[str, str] | None:
    group, verb = (_first(args, ("-R", "--repo", "--hostname")) + ["", ""])[:2]
    if group == "repo" and verb == "create" and _has(args, "--public"):
        return "visibility", "gh repo create --public"
    if group == "repo" and verb == "edit" and _has(args, "--visibility"):
        return "visibility", "gh repo edit --visibility"
    if group == "gist" and verb == "create" and (_has(args, "--public") or "-p" in args):
        return "visibility", "gh gist create --public"
    if group == "secret" and verb in ("set", "delete", "remove"):
        return "keys", f"gh secret {verb}"
    if group in ("ssh-key", "gpg-key") and verb in ("add", "delete"):
        return "keys", f"gh {group} {verb}"
    if group == "repo" and verb == "deploy-key" and set(args) & {"add", "delete"}:
        return "keys", "gh repo deploy-key"
    if group == "auth" and verb == "token":
        return "keys", "gh auth token (it prints the token)"
    if group == "auth" and verb in ("login", "logout", "refresh", "switch"):
        return "accounts", f"gh auth {verb}"
    if group != "api":
        return None
    method, bodies, endpoint, i = "", [], "", 0
    while i < len(args):
        a = args[i]
        if a.startswith("--"):
            name, eq, val = a.partition("=")
        elif len(a) > 2 and a[:2] in GH_API_VALUES:
            name, eq, val = a[:2], "=", a[2:]
        else:
            name, eq, val = a, "", ""
        if name in GH_API_VALUES:
            if not eq:
                i, val = i + 1, (args[i + 1] if i + 1 < len(args) else "")
            if name in ("-X", "--method"):
                method = val.upper()
            elif name in ("-f", "--raw-field", "-F", "--field"):
                bodies.append(val)
            elif name == "--input":
                bodies.append(command if val == "-" else _read_file(val, cwd))
        elif a != "api" and not a.startswith("-") and not endpoint:
            endpoint = a
        i += 1
    method = method or ("POST" if bodies else "GET")
    if method == "GET":
        return None
    return _github_write(f"gh api {method}", method, endpoint, bodies)


def _github_write(what: str, method: str, endpoint: str, bodies: list[str]) -> tuple[str, str] | None:
    """(category, what) of a write to GitHub's REST or GraphQL API that only the owner makes: a secret, a key, a
    collaborator or a member, a repository made public."""
    if SECRETS_API.search(endpoint) or KEYS_API.search(endpoint):
        return "keys", f"{what} {endpoint}"
    if ACCOUNTS_API.search(endpoint):
        return "accounts", f"{what} {endpoint}"
    if any(VISIBILITY.search(b) for b in bodies):
        return "visibility", f"{what} {endpoint} (a repository's visibility)"
    return None


def _http(prog: str, args: list[str], words: list[str], command: str, shell: str) -> tuple[str, str] | None:
    """A REST call to GitHub's API (curl, Invoke-RestMethod...) that _github_write refuses."""
    urls = [a for a in args if "api.github.com" in a or "/api/v3/" in a]
    if not urls:
        return None
    text = _text(args)
    m = re.search(r"(?:^|\s)(?:-[A-Za-z]*X\s*|--request[\s=]+)([A-Za-z]+)", text) or \
        re.search(r"(?i)(?:^|\s)-method[\s:=]+([A-Za-z]+)", text)
    method = m[1].upper() if m else "GET"
    stdin = any(a in ("@-", "-") or a.endswith("@-") for a in args)
    body = command if stdin or shell == "ps" else _text(words)   # PowerShell's -Body @{...} is segments of its own
    sends = method != "GET" or re.search(r"(?i)(?:^|\s)(?:-d|--data[\w-]*|--json|-body|-F|--form)(?:\s|=|$)", text)
    if not sends:
        return None
    return _github_write(f"{prog} {method}", method, re.sub(r"^\w+://[^/]+/(?:api/v3/)?", "", urls[0]), [body])


def _subcommand(prog: str, args: list[str]) -> tuple[str, str] | None:
    pos = _first(args, SUB_VALUES.get(prog, ()))
    for category, subs in SUBCOMMANDS.get(prog, ()):
        for sub in subs:
            sub = (sub,) if isinstance(sub, str) else sub
            if tuple(pos[:len(sub)]) == sub:
                return category, f"{prog} {' '.join(sub)}"
    return None


def _owner_command(words: list[str], cwd: str, shell: str, command: str) -> tuple[str, str] | None:
    """(category, what) when the simple command ``words`` is one of the never-grantable categories' commands."""
    name = re.split(r"[\\/]", words[0])[-1].lower()
    prog, args = _prog(words[0]), words[1:]
    low = [a.lower() for a in args]
    if name == "install.ps1" and any(INSTALL_APPLY.match(a) for a in args):
        return "installer", "install.ps1 -Apply"
    if prog not in TEXT_TOOLS and any(a == "--arm" or a.startswith("--arm=") for a in args):
        return "arming", f"{prog} --arm"
    if prog in PS_OWNER:
        return PS_OWNER[prog], words[0]
    if prog in ACCOUNT_PROGRAMS:
        return "accounts", prog
    if prog == "gh":
        return _gh(args, words, command, cwd)
    if prog in HTTP:
        return _http(prog, args, words, command, shell)
    if prog == "schtasks" and set(low) & {"/create", "/change", "/delete", "-create", "-change", "-delete"}:
        return "scheduled", f"schtasks {next(a for a in low if a.lstrip('/-') in ('create', 'change', 'delete'))}"
    if prog == "sc" and (shell != "ps" or name == "sc.exe"):
        pos = [a for a in low if not a.startswith("\\\\")]
        return ("scheduled", f"sc {pos[0]}") if pos[:1] and pos[0] in SC_SCHEDULED else None
    if prog == "crontab" and not ("-l" in args and not set(args) & {"-e", "-r", "-i", "-"}):
        return "scheduled", "crontab (it installs or edits a crontab)"
    if prog in ("at", "batch", "atrm") and not set(args) & {"-l", "-V", "--help"}:
        return "scheduled", prog
    if prog == "systemctl":
        verb = (_first(args, ("-H", "--host", "-M", "--machine", "-t", "--type", "-p", "--property", "-o",
                              "--output", "-n", "--lines", "--root", "--signal", "-s", "--state")) or [""])[0]
        return ("scheduled", f"systemctl {verb}") if verb in SYSTEMCTL_SCHEDULED else None
    if prog == "systemd-run" and any(a.startswith(("--on-", "--timer-property")) for a in args):
        return "scheduled", "systemd-run with a timer"
    if prog == "reg" and low[:1] == ["add"] and any(RUN_KEY.search(a) for a in args):
        return "scheduled", "reg add of a Run key"
    if prog == "reg" and low[:1] == ["import"]:   # a .reg file sets what it holds: a Run key, or what is not read
        text = _read_file(args[1], cwd) if len(args) > 1 and shell != "ssh" else ""
        if not text or RUN_KEY.search(text) or PERSIST_ENV.search(text):
            return "scheduled", "reg import (a Run key, or a file the guard cannot read)"
    if prog == "aws" and _first(args, SUB_VALUES["aws"])[:2] in (["configure", "list"], ["configure", "get"],
                                                                 ["configure", "list-profiles"]):
        return None
    if prog in ("npm", "pnpm", "yarn") and _first(args)[:2] == ["config", "set"] and \
            re.search(r"(?i)_auth|authtoken|_password", _text(args)):
        return "keys", f"{prog} config set (a registry token)"
    if prog in ("new-itemproperty", "set-itemproperty", "sp", "new-item", "ni") and any(RUN_KEY.search(a)
                                                                                       for a in args):
        return "scheduled", f"{words[0]} of a Run key"
    if prog == "cmdkey" and any(a.startswith(("/add", "/generic", "/delete", "-add", "-generic", "-delete"))
                                for a in low):
        return "keys", "cmdkey (a stored credential)"
    if prog == "ssh-keygen":
        flags = {c for a in args if a.startswith("-") and not a.startswith("--") for c in a[1:]}
        reads = flags & set("lFBQyRH") or ("Y" in flags and set(args) & {"verify", "check-novalidate",
                                                                         "find-principals", "match-principals"})
        return None if reads else ("keys", "ssh-keygen (it creates or changes a key)")
    if prog == "age-keygen" and not set(args) & {"-y", "--version", "-h", "--help"}:
        return "keys", "age-keygen"
    if prog in ("gpg", "gpg2") and any(GPG_SECRET.match(a) for a in args):
        home = next((args[i + 1] for i, a in enumerate(args[:-1]) if a == "--homedir"),
                    next((a.partition("=")[2] for a in args if a.startswith("--homedir=")), ""))
        mine = {os.path.normcase(os.path.expanduser("~/.gnupg")),
                os.path.normcase(os.path.join(os.environ.get("APPDATA", "~"), "gnupg"))}
        if home and shell != "ssh" and os.path.normcase(_path(home, cwd)) not in mine:
            return None   # a throwaway keyring (--homedir elsewhere): not the owner's keys
        return "keys", f"gpg {next(a for a in args if GPG_SECRET.match(a))}"
    if prog == "net" and low[:1] in (["user"], ["localgroup"]):
        changes = any(a.startswith("/") and not a.startswith("/domain") for a in low[1:]) or \
            (low[0] == "user" and len(_first(args[1:])) >= 2)
        return ("accounts", f"net {low[0]}") if changes else None
    if prog in KUBECTL or (prog in ("k3s", "microk8s") and args[:1] == ["kubectl"]):
        args = args[1:] if prog in ("k3s", "microk8s") else args
        verb, pos, opts = _kube(args)
        if verb == "create" and pos[:1] in (["secret"], ["token"]):
            return "keys", f"kubectl create {pos[0]}"
        files = opts.get("-f", []) + opts.get("--filename", [])
        if verb in K_WRITES and files:
            objs, _ = _manifests(files, cwd, shell, "-R" in opts or "--recursive" in opts)
            if any(str(o.get("kind")) == "Secret" for o in objs):
                return "keys", f"kubectl {verb} of a Secret"
        return None
    # brain's own gestures (brain schedule install --apply, brain ipc otel-headers...) are brain.gestures', read by
    # check_owner before this table
    return _subcommand(prog, args)


def _deny_rules(words: list[str], cats: dict[str, dict]) -> tuple[str, str] | None:
    """(category, what) when a category's deny rule (Claude Code's syntax) matches the simple command ``words``, its
    program read as written and by name (gh.exe as gh); brain.permissions matches it, imported only for a rule whose
    program is this one."""
    names = {words[0].lower(), _prog(words[0])}
    texts = {_text(words), _text([_prog(words[0]), *words[1:]])}
    for name, c in cats.items():
        for rule in c.get("deny") or []:
            m = re.match(r"^\w+\(\s*(\S+)", rule)
            if m and "*" not in m[1] and m[1].lower() not in names and _prog(m[1]) not in names:
                continue
            from . import permissions
            for atom in permissions.atoms(rule):
                p = permissions.parse(atom)
                if p and p[0] in permissions.SHELLS and any(permissions.matches(atom, p[0], t) for t in texts):
                    return name, f"{_text(words)[:80]} (deny rule {rule})"
    return None


def _override(command: str, cmds, shell: str, env: str = ALLOW_ENV) -> str | None:
    """What sets the guards' override for later sessions: setx or a registry Environment key, a write into Claude
    Code's settings or a shell profile, or a write whose target the guard cannot resolve ($PROFILE, a path the code
    computes), with BRAIN_GUARD_ALLOW in the command (``env``: the variables looked for, a regular expression; the
    floor adds those that choose the config.json the guard reads, FLOOR_ENV)."""
    found = re.search(env, floor.unspelled(command), re.I)
    if not found:
        return None
    name = re.findall(r"\w+", found.group(0))[-1].upper()
    for words, d, _, _ in actions(cmds, shell, command=command):
        prog, text = _prog(words[0]), floor.unspelled(_text(words))
        if (prog == "setx" and re.search(env, text, re.I)) or PERSIST_ENV.search(words[0]) or \
                (prog in ("set-itemproperty", "new-itemproperty", "sp", "reg") and PERSIST_ENV.search(text)
                 and re.search(env, text, re.I)):
            return f"setting {name} in the user's environment"
        lang = "python" if re.fullmatch(r"python[\d.]*w?|py", prog) else prog
        code = _inline(words[1:], *INLINE[lang][:2]) if lang in INLINE else []
        if code and re.search(env, floor.unspelled(code[0]), re.I) and OVERRIDE_HINT.search(code[0]) and \
                _code_targets(lang, code, d):   # it writes, and names a settings file or a profile
            return f"inline code writing {name} into Claude Code's settings or a shell profile"
    for _, target in shell_writes(cmds, shell):
        unresolved = isinstance(target, Unresolved) and (env == ALLOW_ENV or OVERRIDE_UNRESOLVED.search(target.what))
        if _override_file(target) or unresolved:
            where = f"{target.what} (read as its folder {target})" if isinstance(target, Unresolved) else target
            return f"writing {name} into {where}"
    return None


# An unresolved target that may be a profile or Claude Code's settings ($PROFILE, $HOME/.claude/...): the floor's
# variables (FLOOR_ENV) are common in the Brain's own commands, so only such a write counts for them.
OVERRIDE_UNRESOLVED = lazyre.compile(r"(?i)profile|settings|\.claude|\.\w*rc\b")
GUARD_OFF = floor.GUARD_OFF   # what turns every guard off for later sessions (refused under owner_strict, the floor)
STREAM = lazyre.compile(r"(?<=[^\\/:]):[^\\/]*$")   # an NTFS stream's name (file::$DATA), whatever the system


def _edit_target(inp: dict, tool: str, cwd: str) -> str:
    """A tool edit's file as an absolute path, read as Claude Code opens it (tool_path): the tool's path is literal
    (file.json::$DATA holds no variable)."""
    opened = tool_path(inp.get(EDIT_TOOLS[tool]), cwd)
    return os.path.abspath(opened) if opened else ""


def _edit_text(inp: dict) -> str:
    """What a tool edit writes: its content, new string, new source, or each edit's new string."""
    return "\n".join(str(t) for t in [inp.get("content"), inp.get("new_string"), inp.get("new_source"),
                                      *[e.get("new_string") for e in inp.get("edits") or [] if isinstance(e, dict)]]
                     if t)


def _edit_result(inp: dict, tool: str, target: str) -> tuple[str, str]:
    """(the file's text before, the text the edit leaves): Write's content; Edit's and MultiEdit's replacements
    applied in turn to the current text (an old string the file does not hold: the new one appended, as the most a
    failed edit could add); NotebookEdit's new source appended. A file over 1 MB or unreadable reads as ''."""
    try:
        before = Path(target).read_text(encoding="utf-8", errors="replace") if os.path.getsize(target) < 1 << 20 else ""
    except OSError:
        before = ""
    if tool == "Write":
        return before, str(inp.get("content") or "")
    after = before
    edits = inp.get("edits") if tool == "MultiEdit" else [inp]
    for e in edits or []:
        if not isinstance(e, dict):
            continue
        old, new = str(e.get("old_string") or ""), str(e.get("new_string") or e.get("new_source") or "")
        if old and old in after:
            after = after.replace(old, new) if e.get("replace_all") else after.replace(old, new, 1)
        else:
            after += "\n" + new
    return before, after


def _introduced(pattern: str, before: str, after: str) -> str:
    """The first match of ``pattern`` (case aside) the edit adds: one more in the text it leaves than in the text
    before, both read as the shell and JSON read them (floor.unspelled); '' when it adds none."""
    def count(text: str) -> dict:
        out: dict = {}
        for m in re.finditer(pattern, floor.unspelled(text), re.I):
            key = m.group(0).upper()
            out[key] = out.get(key, 0) + 1
        return out
    was = count(before)
    return next((k for k, n in count(after).items() if n > was.get(k, 0)), "")


def _resolved(target) -> str:
    """A write's target as the file system resolves it (_real: its stream's name dropped, links and junctions
    followed); an unresolved one whose only variable is a stream's name (file::$DATA) read as that file; '' else."""
    if isinstance(target, Unresolved):
        what = STREAM.sub("", target.what.strip("'\""))
        if not what or any(c in what for c in "$`%"):
            return ""
        return _real(os.path.join(str(target), os.path.basename(what.replace("\\", "/"))))
    return _real(STREAM.sub("", str(target))) if target else ""


def _override_file(target) -> bool:
    """Whether a write's target is one of OVERRIDE_FILES, as written or as the file system resolves it (a stream's
    name, a junction or a link to Claude Code's settings or a profile)."""
    return bool(OVERRIDE_FILES.search(str(target)) or OVERRIDE_FILES.search(_resolved(target)))


def session_setting(tool: str, inp: dict) -> bool:
    """Whether a tool call changes a session's Remote Control or permission mode (SESSION_SETTINGS_TOOL), or sets one
    of the app's settings that does (SETTINGS_TOOL with a SECURITY_KEY key)."""
    return bool(SESSION_SETTINGS_TOOL.match(tool) or (SETTINGS_TOOL.match(tool) and isinstance(inp, dict)
                                                     and SECURITY_KEY.search(str(inp.get("key") or ""))))


def check_session_settings(tool: str, inp: dict, cwd: str):
    """(category, reason, request) for a call that changes a session's security settings (wi-brain-guard-session-
    settings): refused to every session, whatever the value (on or off, a higher or a lower mode), and put to the owner
    as an action; the category is security-settings, which the override does not lift (UNLIFTED)."""
    args = {k: v for k, v in (inp or {}).items() if not str(k).startswith("_")}   # _consent is the app's
    what = f"{tool.rsplit('__', 1)[-1]} " + " ".join(f"{k}={json.dumps(v, ensure_ascii=False)}"
                                                       for k, v in sorted(args.items()))
    req = {"ref": _ref(f"{tool}\0{json.dumps(args, sort_keys=True)}"), "category": "security-settings",
           "what": what.strip()[:300], "command": None, "cwd": cwd, "shell": None}
    why = (owner_categories().get("security-settings") or {}).get("why") or         "a session's Remote Control and permission mode are switched in the app, by its owner"
    return "security-settings", (f"{tool} refused: security-settings is {config.owner_of()}'s alone "
                                 f"({why.rstrip('.')}); they switch it in the app"), req


# Remote Control's three exceptions (wi-brain-guard-rc-archive; the owner's ADRs of 2026-11-04 on archiving and on
# the coordinators' handover). A coordinator is marked by the name the session that started it gave it (the app's
# spawnedFrom.name, fixed at the start), never by its title, which a session can change.
RC_TOOL = lazyre.compile(r"^mcp__ccd_session_mgmt__set_remote_control$")   # the desktop app's own server only
COORDINATOR_NAME = lazyre.compile(r"(?i)^(?:coordinat(?:or|eur)-[a-z0-9]{1,3}|coordination-du-brain(?:-[a-z0-9-]*)?)$")
COORDINATOR_TITLE = lazyre.compile(r"(?i)^\s*(?:coordination du brain|brain coordinat(?:ion|or))\b")   # refusals only
HANDOVER_DIR = "handover"    # <BRAIN_HOME>/handover/: the coordinators' hand-over notes (*.md)
HANDOVER_NOTE_S = 6 * 3600   # a hand-over note counts this long after it was last written
# A note written a moment ago may carry an mtime a hair after time.time() (Windows before Python 3.13: time.time()
# reads a coarser clock than NTFS stamps the file with): that much ahead is now, never "not written yet".
CLOCK_SKEW_S = 2.0
HANDOVER_HEAD = 2000         # the note's opening, whose first app id says whose note it is
HANDOVER_MAX = 512_000       # a bigger file is not read
HANDOVER_ROOTS = "roots.json"   # <BRAIN_HOME>/handover/roots.json: the chain roots the owner marked
LOCAL_ID = lazyre.compile(r"(?<![\w-])local_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![\w-])")
RC_FINISHED = ("idle", "ended")   # the states of a finished session (brain.sessions.state_of)
RC_LIVE = ("running", "idle", "asking", "stale")   # a successor's: not archived, ended or unknown on this machine
# A successor with no transcript yet (unknown) counts as starting this long after its app file's createdAt: the
# outgoing coordinator turns its Remote Control on seconds after start_session, before its first turn is written.
HANDOVER_START_S = 10 * 60


def _created_age(node: dict, now: float | None = None) -> float | None:
    """Seconds since a session was created by its app file's ``createdAt`` (milliseconds, sessions.APP_KEYS'
    ``created``), never the ledger's; None when it is missing or not a finite positive number."""
    import math
    import time
    created = node.get("created")
    if not isinstance(created, (int, float)) or isinstance(created, bool) or not math.isfinite(created) or \
            created <= 0:
        return None
    return (time.time() if now is None else now) - created / 1000


def _coordinator(node: dict, titles: bool = False) -> bool:
    """Whether a session is a Brain coordinator by its name (given by the session that started it); ``titles`` also
    takes its title, for a refusal only (a live coordinator keeps its Remote Control)."""
    return bool(COORDINATOR_NAME.fullmatch(str(node.get("name") or "")) or
                titles and COORDINATOR_TITLE.match(str(node.get("title") or "")))


def handover_note(host_id: str, now: float | None = None, age_s: float = HANDOVER_NOTE_S) -> Path | None:
    """The session's hand-over note: a ``*.md`` (a regular file, no link) in <BRAIN_HOME>/handover/ written in the
    last ``age_s`` (HANDOVER_NOTE_S) whose first app id, in its opening (HANDOVER_HEAD characters), is the session's;
    None without one. A note that names it after another id (its successor's, which names its predecessor) is not its own."""
    import stat
    import time

    from . import sessions
    if not sessions.HOST_RE.match(host_id or ""):
        return None
    now = time.time() if now is None else now
    d = paths.brain_home() / HANDOVER_DIR
    try:
        files = [(f, f.lstat()) for f in d.glob("*.md")]
    except OSError:
        return None
    for f, st in sorted(files, key=lambda x: -x[1].st_mtime):
        if not stat.S_ISREG(st.st_mode) or not (-CLOCK_SKEW_S <= now - st.st_mtime <= age_s) or \
                st.st_size > HANDOVER_MAX:
            continue
        try:
            first = LOCAL_ID.search(f.read_text(encoding="utf-8", errors="replace")[:HANDOVER_HEAD])
        except OSError:
            continue
        if first and first.group(0) == host_id:
            return f
    return None


def roots_file() -> Path:
    """The chain roots the owner marked (``brain handover root``, in their own terminal): sessions may not write it."""
    return paths.brain_home() / HANDOVER_DIR / HANDOVER_ROOTS


def chain_roots() -> dict[str, dict]:
    """{app id: {at, reason}} of the chain roots the owner marked; {} when the file is missing or unreadable, or when
    it or its folder is a link (the mark is a regular file where the engine writes it)."""
    f = roots_file()
    if os.path.normcase(os.path.realpath(f)) != os.path.normcase(os.path.abspath(f)):
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    rows = data.get("roots") if isinstance(data, dict) else None
    if not isinstance(rows, dict):
        return {}
    from . import sessions
    return {h: r for h, r in rows.items() if sessions.HOST_RE.match(str(h)) and isinstance(r, dict)}


def chain_root(host: str, node: dict) -> bool:
    """Whether a session is a chain root: the owner marked its id (roots.json) and the app's files name no session
    that started it (the owner did). A marked id whose file names a parent is no root: a session started it."""
    return bool(node) and not node.get("parent") and host in chain_roots()


def app_reader(index: dict):
    """meta(host): one session's own app file, read again now (the index may be cached), {} when the index does not
    know it, when it is in two account folders, or when the file names another id."""
    from . import sessions
    dirs = sessions.app_dirs()

    def meta(host: str) -> dict:
        if host not in index or sum((d / f"{host}.json").is_file() for d in dirs) != 1:
            return {}
        m = sessions.app_meta(host)
        return {**m, "source": "app"} if m.get("host_id") == host else {}
    return meta


def handover_why(caller: str, me: dict, meta, now: float | None = None) -> str:
    """'' when ``caller`` (its app file ``me``) may hand over, else the first condition that fails: a coordinator by
    name started by a coordinator by name or by a chain root, or a chain root itself (wi-brain-handover-command: the
    parent condition is lifted for a root, which the owner started); its hand-over note written."""
    root = chain_root(caller, me)
    if not root and not _coordinator(me):
        return ("this session is not a Brain coordinator (the name its starter gave it), nor a chain root the owner "
                "marked (brain handover root)")
    parent = str(me.get("parent") or "")
    if not root and not (parent and (_coordinator(meta(parent)) or chain_root(parent, meta(parent)))):
        return ("this session was not started by a Brain coordinator (the name its starter gave it), nor by a "
                "chain root the owner marked (brain handover root)")
    if handover_note(caller, now) is None:
        return (f"no hand-over note of {caller} (its first app id) in {HANDOVER_DIR}/ written in the last "
                f"{HANDOVER_NOTE_S // 3600} h")
    return ""


def successor_state_of(m: dict, now: float | None = None) -> tuple[str, str]:
    """(a successor's state, or ``starting`` for an unknown one created in the last HANDOVER_START_S; what is known of
    an unknown one's start, '' otherwise)."""
    from . import sessions
    st = "archived" if m.get("archived") else sessions.state_of(m, {}, now)
    if st != "unknown":
        return st, ""
    age = _created_age(m, now)
    if age is None:
        return st, "no transcript yet and its creation time cannot be read"
    if not 0 <= age <= HANDOVER_START_S:
        return st, (f"no transcript yet and was created {int(age)} s ago, beyond the {HANDOVER_START_S // 60} min "
                    "a starting successor gets")
    return "starting", f"has no transcript yet and was created {int(age)} s ago"


def successors(caller: str, index: dict, meta, now: float | None = None) -> list[str]:
    """The coordinators ``caller`` started that are detached and live (or starting) on this machine: its
    successors."""

    def ok(m: dict) -> bool:
        return bool(m) and m.get("parent") == caller and _coordinator(m) and m.get("detached") is True and \
            successor_state_of(m, now)[0] in RC_LIVE + ("starting",)
    return [h for h, m in sorted(index.items()) if m.get("parent") == caller and ok(meta(h))]


def app_caller(payload: dict, unread: list[str] | None = None):
    """(the caller's app id, the app's index, its :func:`app_reader`, the caller's app file) for a hook's payload, else why not (a str): the
    app's files absent, the payload's transcript in none or in two of them, the environment's app id another, or the
    caller's own file unreadable or naming another transcript. Read from the desktop app's own files only, each parsed
    now: never the index's cache (sessions.app_cache), which a session may write (review of the PR, F7). ``unread``
    takes the names of the app's files that cannot be read (sessions.app_index)."""
    from . import sessions
    index = sessions.app_index(cached=False, unread=unread)
    if index is None:
        return "the desktop app's session files are not on this machine"
    sid = str(payload.get("session_id") or "")
    callers = [h for h, m in index.items() if sid and m.get("session") == sid]
    if len(callers) != 1:
        return "this session is not in the desktop app's session files"
    caller = callers[0]
    own = sessions.here()["host_id"]
    if own and own != caller:
        return "this session's app id and its transcript's disagree"
    meta = app_reader(index)
    me = meta(caller)
    if not me or me.get("session") != sid:
        return "this session's own app file cannot be read, or names another transcript"
    return caller, index, meta, me


def remote_control(payload: dict, now: float | None = None) -> tuple[str | None, str]:
    """(case, why) for a set_remote_control call: ``archive`` (off on a finished session the caller started, or one
    of the caller's chain that :func:`archive` would let it archive now),
    ``handover-on`` (on for the coordinator the caller started to succeed it) or ``handover-off`` (off on the caller
    itself at that handover, its successor detached), else None and why it is none of them. Read at zero token from
    the desktop app's own session files (brain.sessions.app_index and app_meta: who started whom, the names,
    archived and detached flags, the creation time) and the hand-over notes, never from the ledger's SessionStart
    events or the brief hash, which any session can append to; what cannot be read is a refusal, never a guess.
    A successor counts when it is live (RC_LIVE) or starting: no transcript yet (unknown) but created by its own app
    file's createdAt in the last HANDOVER_START_S; an unknown one created earlier, or whose creation time cannot be
    read, does not."""
    from . import sessions
    inp = payload.get("tool_input") or {}
    enabled, target = inp.get("enabled"), inp.get("session_id")
    if not isinstance(enabled, bool) or not isinstance(target, str) or not target.strip():
        return None, "its session_id or enabled cannot be read"
    target, unread = target.strip(), []
    found = app_caller(payload, unread)
    if isinstance(found, str):
        return None, found
    caller, index, meta, me = found

    def mine(m: dict) -> bool:
        return bool(m) and m.get("parent") == caller

    def state(m: dict) -> str:
        return "archived" if m.get("archived") else sessions.state_of(m, {}, now)

    def successor_state(m: dict) -> tuple[str, str]:
        return successor_state_of(m, now)

    def handover() -> str:   # '' when the caller is a coordinator at its handover, else why not
        return handover_why(caller, me, meta, now)

    if target in ("self", caller):
        if enabled:
            return None, "a session never turns its own Remote Control on"
        why = handover()
        if why:
            return None, why
        succ = successors(caller, index, meta, now)
        if not succ:
            return None, "it has started no live coordinator to succeed it, detached"
        named = [f"{h} (starting: {why})" if st == "starting" else h
                 for h in succ for st, why in [successor_state(meta(h))]]
        return "handover-off", f"off on itself at its handover to {', '.join(named)}"
    node = meta(target) if sessions.HOST_RE.match(target) else {}
    if not node:
        return None, f"{json.dumps(target[:80], ensure_ascii=False)} is not in the desktop app's session files"
    if not mine(node):
        why = f"{target} was not started by this session"
        # off in the archive's scope, but only where the archive passes: a session keeps no way to turn it on again
        if enabled or target == me.get("parent") or not chain_scope():
            return None, why
        left = _chain_why(caller, target, node, index, meta, unread) or _chain_left(target, node, index, meta, now)
        return (None, f"{why}: {left}") if left else \
            ("archive", f"off on {target}, a finished session a coordinator it relieved started, before archiving it")
    st = state(node)
    if enabled:
        if not _coordinator(node):
            return None, f"{target} is not a Brain coordinator (the name this session gave it), so not a successor"
        why = handover()
        if why:
            return None, why
        sst, how = successor_state(node)
        if sst == "starting":
            return "handover-on", f"on for {target}, the coordinator it started to succeed it, which {how}"
        if sst not in RC_LIVE:
            return None, f"{target} is {sst}: {how}" if how else f"{target} is {sst}"
        return "handover-on", f"on for {target}, the coordinator it started to succeed it"
    if _coordinator(node, titles=True) and st not in ("archived", "ended"):
        return None, f"{target} is a live coordinator, which stays in Remote Control"
    if st not in RC_FINISHED:
        return None, f"{target} is {st}, not finished"
    return "archive", f"off on {target}, a finished session it started, before archiving it"


# The archive case (wi-brain-coordinator-handover-no-prompt; the owner's answer of 2026-11-18): session-archive's level
# auto lifts the app's approval card (brain.automation.enforce; before wi-brain-automation-guard, the owner's allow
# rule); this guard holds it to the coordinator's family. A call passes its conditions (allowed at auto, the guard's
# ask at ask) only for a finished session the caller started, or for the caller's predecessor at a hand-over,
# with no child left blocking, its PRs merged or closed and its folder clean (the app removes its worktree); any other
# call, and an error, gets permissionDecision ask: the card, which the allow rule cannot lift.
ARCHIVE_TOOL = lazyre.compile(r"^mcp__ccd_session_mgmt__archive_session$")   # the desktop app's own server only
PR_DONE = ("MERGED", "CLOSED")   # the app's prs[].state that leave no work open; any other, or none, is open
GIT_S = 3   # each git call in the target's folder, at most (five per folder: config, top, gitlinks, status, ignored)
GIT_TOTAL_S = 15   # every git call of one archive_session together, at most, whatever the number of folders (cwd and
                   # worktreePath): well inside the hook's 30 s (hooks.json), since a hook Claude Code kills lets the
                   # call through to the owner's allow rule, with no card
# The app refreshes its file's prs[].state on its own schedule, minutes behind GitHub (wi-brain-archive-waits-stale-pr-
# state): a PR the file holds open is confirmed with gh before it counts, GitHub's MERGED or CLOSED winning; gh absent,
# slow, failing or answering anything else leaves the app's state (fail closed).
GH_S = 3   # each gh pr view of one archive_session, at most
GH_TOTAL_S = 4   # every gh call of one archive_session together, at most, gate and archive case together (one pass)
GH_MARGIN_S = 1.0   # left to the guard before the archive call's soft deadline (DEADLINES: out of time, the card)
GH_REPO = lazyre.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+$")   # owner/name as the app writes it, never an option
ARCHIVE_BOUND = ("a finished session this one started, or its predecessor at a hand-over, with no child blocking, its "
                 "PRs merged or closed and its worktree clean")
CHAIN_BOUND = ("a finished session this one or a coordinator it relieved started, or its predecessor at a hand-over, "
               "with no child blocking, its PRs merged or closed and its worktree clean")
# The chain (config.json automation.archive_scope: chain; wi-brain-archive-auto-never-seen). What only holds a session
# back reads wide: a coordinator's word anywhere in a name or a title (a lot about one gets the card).
COORDINATOR_WORD = lazyre.compile(r"(?i)coordinat(?:or|eur|rice|ion)|coordonnat")   # refusals only
COORDINATOR_OPENS = lazyre.compile(r"(?i)^\W*(?:(?:brain|the|le|la)\W+)?(?:coordinat(?:or|eur|rice|ion)|coordonnat)")
CHAIN_MAX = 500   # the hand-overs read up a chain, at most
OWNER_RECENT_S = 3600   # a session of the chain the owner wrote to this recently is theirs still: the card
CHAIN_READ = 64 * 1024 * 1024   # a transcript of the chain is read whole for the tasks it awaits; one over this: the card
GIT_SAFE = ("-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", "-c", "submodule.recurse=false",
            "-c", f"core.hooksPath={os.devnull}")
# What the target repo's own config may declare that runs a program during git status and that no -c switches off: a
# filter driver (clean, smudge, process), or an include that could declare one; read first, without running anything,
# and asked when found (review of the PR, F5).
GIT_RUNS = r"^(filter\.|include\.|includeif\.)"


def _git_env() -> dict:
    """The environment of the archive case's git calls: none of the hook's GIT_ variables (GIT_DIR, GIT_CONFIG_*,
    GIT_EXTERNAL_DIFF...), no system config and an empty global one (GIT_CONFIG_NOSYSTEM, GIT_CONFIG_GLOBAL): only the
    repo's own config can declare a program, and :data:`GIT_RUNS` reads it first. No optional lock, no prompt."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    return {**env, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0"}


def _git_timeout(deadline: float | None) -> float:
    """One git call's timeout: GIT_S, cut to what is left before ``deadline`` (time.monotonic(), GIT_TOTAL_S after the
    archive case's first call); TimeoutExpired, the card, once nothing is left."""
    import time
    left = GIT_S if deadline is None else min(GIT_S, deadline - time.monotonic())
    if left <= 0:
        raise subprocess.TimeoutExpired("git", GIT_TOTAL_S)
    return left


def _git_runs_why(cwd: str, env: dict, deadline: float | None = None) -> tuple[str, tuple[str, ...]]:
    """('', the -c options that keep git's line-ending settings) when the repo's own config (local and worktree, its
    includes followed) declares no filter driver nor include (:data:`GIT_RUNS`), else (why git may run a program
    there, ()). Read once with every scope (a config read runs no filter), the hook's GIT_ variables dropped: the
    system's and global core.autocrlf and core.eol (Git for Windows sets the first) are carried to the isolated calls
    of :func:`_git_env`, whose status would else see a clean CRLF checkout as changed. What cannot be read is no
    pass."""
    if os.path.lexists(os.path.join(cwd, ".gitmodules")):
        return f"{cwd} has submodules, whose own config git status would follow", ()
    read = {k: v for k, v in env.items() if k not in ("GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_GLOBAL")}
    try:
        r = _run(["git", *GIT_SAFE, "config", "--show-scope", "--get-regexp", GIT_RUNS + r"|^core\.(autocrlf|eol)$"],
                 cwd, timeout=_git_timeout(deadline), env=read)
    except (OSError, subprocess.SubprocessError, ValueError):
        return f"git cannot read the config of {cwd}", ()
    if r.returncode not in (0, 1):   # 1: no key matches
        return f"git cannot read the config of {cwd}", ()
    keys, keep = set(), {}
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        scope, _, rest = line.partition("\t")
        key, _, value = rest.partition(" ")
        if key in ("core.autocrlf", "core.eol"):
            if value.strip().lower() in ("true", "false", "input", "lf", "crlf", "native"):
                keep[key] = value.strip().lower()   # the last scope wins, as git reads it
        elif scope in ("local", "worktree", "command"):
            keys.add(key)
    if keys:
        return (f"{cwd}'s git config declares {', '.join(sorted(keys)[:5])}: a program git would run during git "
                "status"), ()
    return "", tuple(x for k, v in keep.items() for x in ("-c", f"{k}={v}"))


def _gitlinks_why(cwd: str, env: dict, safe: tuple, deadline: float | None) -> str:
    """'' when the index holds no gitlink (mode 160000: a nested repo committed with or without .gitmodules, in which
    git status would run git under that repo's own config), else why not."""
    r = _run(["git", *safe, "ls-files", "-s", "-z"], cwd, timeout=_git_timeout(deadline), env=env)
    if r.returncode:
        return f"git cannot list the index of {cwd}"
    links = [e.split(b"\t", 1)[-1].decode("utf-8", "replace") for e in r.stdout.split(b"\0")
             if e.startswith(b"160000 ")]
    return f"{cwd} holds nested repo(s) git status would enter: {', '.join(links[:5])}" if links else ""


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def folder_why(cwd, deadline: float | None = None) -> str:
    """'' when a session's folder holds no change git sees and nothing git ignores but caches (brain.tidy.lost_ignored,
    what brain tidy names before a removal), or is gone (its worktree removed), else why not. The folder must be its
    checkout's top (``git rev-parse --show-toplevel``): git would otherwise read a parent repo that ignores it. git runs
    by its path (:func:`_run`) with its file-system monitor, untracked cache, hooks and submodule recursion off, no
    optional lock, no system or global config (:func:`_git_env`), GIT_S each and all of them before ``deadline``
    (:func:`_git_timeout`: the archive case gives GIT_TOTAL_S to every folder together), and only once the repo's
    config declares no filter nor include and it has no submodule (:func:`_git_runs_why`)."""
    if not isinstance(cwd, str) or not cwd.strip():
        return "its worktree cannot be read from its app file"
    if not os.path.isabs(cwd):
        return f"its worktree {json.dumps(cwd[:200], ensure_ascii=False)} is not an absolute path"
    if not os.path.lexists(cwd):
        return ""
    if not os.path.isdir(cwd):
        return f"{cwd} is not a folder"
    env = _git_env()
    runs, eol = _git_runs_why(cwd, env, deadline)
    if runs:
        return runs
    safe = (*GIT_SAFE, *eol)
    try:
        top = _run(["git", *safe, "rev-parse", "--show-toplevel"], cwd, timeout=_git_timeout(deadline), env=env)
        if top.returncode or not _same(top.stdout.decode("utf-8", "replace").strip(), cwd):
            return f"{cwd} is not the top of a checkout git can read"
        links = _gitlinks_why(cwd, env, safe, deadline)
        if links:
            return links
        r = _run(["git", *safe, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=all"], cwd,
                 timeout=_git_timeout(deadline), env=env)
    except (OSError, subprocess.SubprocessError, ValueError):
        return f"git cannot run in {cwd}"
    if r.returncode:
        return f"{cwd} is not a checkout git can read"
    n = len([line for line in r.stdout.splitlines() if line.strip()])
    if n:
        return f"{cwd} has {n} uncommitted change(s) the archive would remove with its worktree"
    return _ignored_why(cwd, env, deadline, safe)


def _ignored_why(cwd: str, env: dict, deadline: float | None = None, safe: tuple = GIT_SAFE) -> str:
    """'' when git ignores nothing in the checkout ``cwd`` but caches and folder links (brain.tidy's own reading before
    a removal), else what the archive would remove with it."""
    from . import tidy
    try:
        r = _run(["git", *safe, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory",
                  "--no-empty-directory"], cwd, timeout=_git_timeout(deadline), env=env)
    except (OSError, subprocess.SubprocessError, ValueError):
        return f"git cannot list what {cwd} ignores"
    if r.returncode:
        return f"git cannot list what {cwd} ignores"
    lost = sorted(x for x in r.stdout.decode("utf-8", "replace").split("\0") if x and not tidy._regenerable(x)
                  and not tidy._folder_link(os.path.join(cwd, x.rstrip("/"))))
    return (f"{cwd} holds {len(lost)} path(s) git ignores that the archive would remove with its worktree: "
            f"{', '.join(lost[:5])}") if lost else ""


def archive(payload: dict, now: float | None = None) -> tuple[str | None, str]:
    """(case, why) for an archive_session call: ``child`` (a finished session the caller started, not a coordinator)
    or ``predecessor`` (the Brain coordinator or chain root that started the caller, whose live detached coordinator
    successor the caller is: brain handover check's predecessor line) or, with config.json automation.archive_scope at
    ``chain``, ``chain`` (a finished session, no coordinator, that a coordinator the caller relieved started:
    :func:`relieved`), else None and why it is none of them. Each needs the
    target finished (idle or ended), none of its children blocking (each archived or detached: the app archives a
    finished one with it), every PR of its app file merged or closed, and the worktrees the app may remove with it
    (:func:`_removed_with`) clean or gone (:func:`folder_why`); ``chain`` also that nothing of it is in doubt, whether
    the two gates are on or not (:func:`_chain_left`).
    Read from the desktop app's own files and git, as :func:`remote_control`; what cannot be read is no pass."""
    from . import sessions
    target = (payload.get("tool_input") or {}).get("session_id")
    if not isinstance(target, str) or not sessions.HOST_RE.match(target.strip()):
        return None, "its session_id is not another session's app id (local_<uuid>): a session's own archive is the " \
                     "owner's"
    target, unread = target.strip(), []
    found = app_caller(payload, unread)
    if isinstance(found, str):
        return None, found
    caller, index, meta, _ = found
    if target == caller:
        return None, "a session's own archive is the owner's"
    node = meta(target)
    if not node:
        return None, f"{target} is not in the desktop app's session files"
    if node.get("archived"):
        return None, f"{target} is archived already"
    case, why = _archive_family(caller, target, node, index, meta, now, unread)
    if case:
        why = (_chain_left if case == "chain" else _archive_left)(target, node, index, meta, now)
    if not case or why:
        return None, why
    what = {"child": "a finished session it started", "predecessor": "its predecessor, at the hand-over",
            "chain": "a finished session a coordinator it relieved started"}[case]
    return case, (f"{target}, {what}: no child blocking, its PRs merged or closed, its worktree clean or gone"
                  f"{_passed_over(target)}")


def _passed_over(target: str) -> str:
    """The real question the archive gate let pass because the archive was its wrap-up's one button (brain.asks,
    ``offer``), for the ledger's row; '' when there is none, or the gate is off and read nothing."""
    ask = _ask_of(target) if archive_waits_on() else None
    return f"; its wrap-up asked « {ask['text']} » above its archive button, unanswered" if ask and ask.get("offer") \
        else ""


def _archive_family(caller: str, target: str, node: dict, index: dict, meta, now, unread) -> tuple[str | None, str]:
    """(``child``, ``predecessor`` or ``chain``, '') when ``target`` (its app file ``node``) is of the caller's family,
    else (None, why not)."""
    if node.get("parent") == caller:
        if _coordinator(node, titles=True):
            return None, f"{target} is a coordinator: its own successor archives it at the hand-over"
        return "child", ""
    if target != meta(caller).get("parent"):
        why = f"{target} was not started by this session, nor is it the coordinator that started it"
        if not chain_scope():
            return None, why
        held = _chain_why(caller, target, node, index, meta, unread)
        return (None, f"{why}, nor of its chain: {held}") if held else ("chain", "")
    if not (_coordinator(node) or chain_root(target, node)):
        return None, (f"{target}, which started this session, is not a Brain coordinator (the name its starter gave "
                      "it) nor a chain root the owner marked")
    if caller not in successors(target, index, meta, now):
        return None, (f"this session is not {target}'s successor (a Brain coordinator by name it started, live and "
                      "detached)")
    if handover_note(target, now) is None:
        return None, (f"no hand-over note of {target} (its first app id) in {HANDOVER_DIR}/ written in the last "
                      f"{HANDOVER_NOTE_S // 3600} h")
    return "predecessor", ""


def chain_scope() -> bool:
    """Whether config.json's automation.archive_scope is ``chain`` (brain.automation.archive_scope, which never raises
    and reads the narrowest scope where it cannot read)."""
    return automation.archive_scope() == "chain"


def _may_coordinate(m: dict) -> bool:
    """Whether a session may be a coordinator, for a refusal only: by its name, or by a name or a title that opens as
    one's. A fork of the owner's is a copy, not one a coordinator started."""
    return not m.get("fork") and (_coordinator(m, titles=True) or
                                  any(COORDINATOR_OPENS.match(str(m.get(k) or "")) for k in ("name", "title")))


def _says_coordinator(m: dict) -> bool:
    """Whether a session's name or title holds a coordinator's word anywhere, for a refusal only."""
    return any(COORDINATOR_WORD.search(str(m.get(k) or "")) for k in ("name", "title"))


def relieved(caller: str, meta, index: dict) -> tuple[list[str], str]:
    """(the coordinators ``caller`` relieved, its predecessor first, up through any number of hand-overs; why the walk
    stops after the last). Read in the desktop app's own files alone, never in a note, which a session writes. A
    successor is a coordinator by name (given by its starter), detached, no fork of the owner's, and the only
    coordinator its starter started: of two, one may be another area's, and no file says which (of one detached, the
    word anywhere in its name or title is enough: another area names its own as it likes). Its starter is a
    coordinator by name or a chain root, and archived: a live one may be at work between two turns."""
    out: list[str] = []
    cur, me = caller, meta(caller)
    while len(out) < CHAIN_MAX:
        up = str(me.get("parent") or "")
        if out and not up:
            return out, f"{cur} is the first of the chain"
        if not up or me.get("fork") or not _coordinator(me):
            return out, f"{cur} is not a Brain coordinator that another started (the name its starter gave it)"
        if me.get("detached") is not True:
            return out, f"{cur} is not detached from {up}, which started it: no hand-over"
        others = [h for h, m in index.items() if m.get("parent") == up and h != cur and (
            _may_coordinate(m) or m.get("detached") and not m.get("fork") and _says_coordinator(m))]
        if others:
            return out, f"{up} started another coordinator than {cur} ({others[0]}): which one relieved it is not said"
        m = meta(up)
        if not (_coordinator(m) or chain_root(up, m)):
            return out, (f"{up}, which started {cur}, is not a Brain coordinator (the name its starter gave it) nor a "
                         "chain root the owner marked")
        if up in out:
            return out, f"{up} comes twice in the chain"
        if not m.get("archived"):
            return out, f"{up} is not archived yet: archive it first, at the hand-over"
        out.append(up)
        cur, me = up, m
    return out, f"more than {CHAIN_MAX} hand-overs"


def _chain_why(caller: str, target: str, node: dict, index: dict, meta, unread: list[str]) -> str:
    """'' when ``target`` (its app file ``node``) is a session, no coordinator, that a coordinator ``caller`` relieved
    started (:func:`relieved`), else why not. Held back too: a session the owner forked (its file names the session
    it was forked from as its starter), one kept from the app's own archive (``autoArchiveExempt``), one that ran on
    another machine, one the owner nested under a session of no coordinator of the chain (``displayParentSessionId``),
    and any while one of the app's files cannot be read (``unread``): it may be the other coordinator, or a child."""
    if _says_coordinator(node) or any(m.get("parent") == target and _may_coordinate(m) for m in index.values()):
        return f"{target} is a coordinator (its name, its title, or one it started): its own successor archives it"
    if not node.get("parent") or node.get("fork"):
        return f"{target} was started by the owner"
    if node.get("exempt"):
        return f"{target} is kept from the app's automatic archive"
    if node.get("remote"):
        return f"{target} ran on another machine: what its worktree holds cannot be seen from here"
    chain, stop = relieved(caller, meta, index)
    if node["parent"] not in chain:
        return stop
    if node.get("under") and node["under"] not in (caller, *chain):
        return f"{target} was placed under {node['under']}, which is not of this chain"
    return f"the app's file(s) {', '.join(unread[:3])} cannot be read: who started whom is not sure" if unread else ""


def _chain_left(target: str, node: dict, index: dict, meta, now) -> str:
    """:func:`_archive_left` for a session of the chain, which its archiver did not start and may know nothing of: a
    doubt holds it too (:func:`_chain_waits`), and so does a transcript written to since this run's first look at it,
    the last step before the pass (each condition was read once, some by a gate before this case)."""
    seen = _first_look(target)
    why = _archive_left(target, node, index, meta, now) or _chain_waits(target, now)
    if why:
        return why
    return "" if seen is not None and seen == _written(target) else f"{target} was written to while it was judged"


def _written(target: str) -> tuple[int, int] | None:
    """(size, time) of ``target``'s transcript now, None when it cannot be read or is not here."""
    from . import asks
    _, f = asks.of_host(target)
    try:
        st = f.stat() if f is not None else None
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns) if st else None


def _first_look(target: str) -> tuple[int, int] | None:
    """:func:`_written` at this guard run's first reading of ``target``, a gate's included (kept on its _Clock, as
    :func:`_gh_run`); now, outside a run."""
    clock = getattr(_local, "clock", None)
    if clock is None:
        return _written(target)
    if not hasattr(clock, "looks"):
        clock.looks = {}
    if target not in clock.looks:
        clock.looks[target] = _written(target)
    return clock.looks[target]


def _chain_waits(target: str, now) -> str:
    """'' when nothing of ``target`` is in doubt, else what: it waits on the owner (the gate's conditions,
    :func:`waits_of`, then a question only the owner's own message answers, brain.asks.waiting); they wrote to it less
    than OWNER_RECENT_S ago; a background task of its own runs; a proposal card, a wakeup or a cron stands
    (brain.standing); its notes leave a point to no item, its hand-over note read whatever its age. Held whether
    config.json turns the two gates on or not. A note it cannot read holds it, and an error is the caller's to turn into
    no pass."""
    import time

    from . import asks, background, sessions, standing, transcript
    owner, now = config.name_of(), time.time() if now is None else now
    waits = waits_of(target)
    if waits:
        return f"{target} waits on {owner}: {'; '.join(waits)}"
    sid, f = asks.of_host(target)
    if f is None:
        return f"{target}'s transcript is not on this machine"
    ask, spoke = asks.waiting(f)
    if ask:
        return f"{target} waits on {owner}: {_ask_text(ask, owner)}"
    at = transcript.parse_ts(spoke)
    if spoke is not None and (at is None or now - at.timestamp() < OWNER_RECENT_S):
        return f"{owner} wrote to it less than {OWNER_RECENT_S // 3600} h ago (or when is not said): {target}"
    if f.stat().st_size > CHAIN_READ:
        return f"{target}'s transcript is over {CHAIN_READ // 1024 // 1024} MiB: the tasks it awaits cannot be read"
    tasks = background.awaited(sid, most=CHAIN_READ)
    if tasks:
        return f"{target} waits on {len(tasks)} background task(s) of its own, whose end would wake it"
    stands = standing.of(f, now)
    if stands:
        return f"{target} still has {'; '.join(stands[:5])}"
    if not sessions.app_worktrees(target)[1]:
        return "the app's register of worktrees cannot be read"
    n, text, unread = leftovers_of(target, float("inf"))
    if n or unread:
        return f"{target}'s note(s) leave {n} point(s) to no item: {text}" if n else f"{target}'s note(s): {unread}"
    return ""


def _archive_left(target: str, node: dict, index: dict, meta, now) -> str:
    """'' when ``target`` leaves nothing behind (finished, no child blocking, its PRs merged or closed, the worktrees
    :func:`_removed_with` names clean or gone), else what it leaves."""
    from . import sessions, succession
    st = sessions.state_of(node, {}, now)
    if st not in RC_FINISHED:
        return f"{target} is {st}, not finished"
    blocking = [c["id"] for c in succession.children(target, index, meta, now, waits=False)
                if c["verdict"] == "blocking"]
    if blocking:
        return (f"{target} has {len(blocking)} child session(s) neither archived nor detached, which the archive would "
                f"take with it or which still work: {', '.join(blocking[:5])}")
    work = sessions.app_work(target)
    if work is None:
        return f"{target}'s app file cannot be read again"
    left = prs_open(work["prs"])
    if left:
        named = ", ".join(f"{r or '?'}#{n or '?'} ({s or 'no state'})" for r, n, s in left[:5])
        return f"{target} has {len(left)} PR(s) neither merged nor closed: {named}"
    return folders_why(_removed_with(target, work))


def _removed_with(target: str, work: dict) -> list[str]:
    """The folders the app may remove with the session: its file's ``worktreePath``, the worktrees the app's own
    register leases to it (brain.sessions.app_worktrees), and the linked worktree it ran in, whatever the register says
    of that one (:func:`_ran_in_worktree`). While that register cannot be read whole, its folder too, whatever it is."""
    from . import sessions
    leased, whole = sessions.app_worktrees(target)
    own = [] if work["worktree"] is None else [work["worktree"]]
    own += [f for f in leased if f not in own]
    if not whole:
        return [*own, *(f for f in work["folders"] if f not in own)]
    ran = _ran_in_worktree(work["cwd"])
    return own if ran is None or ran and any(f and _same(ran, f) for f in own) else [*own, ran]


def _ran_in_worktree(cwd: str) -> str | None:
    """The linked worktree the folder ``cwd`` is in, by its path or by where it leads (a junction, a link), ``cwd``
    itself when it cannot tell (none given, not absolute); None for a plain folder, a main checkout or a folder that is
    gone."""
    if not cwd.strip() or not os.path.isabs(cwd):
        return cwd
    if not os.path.lexists(cwd):
        return None
    return _linked_top(cwd) or _linked_top(os.path.realpath(cwd))


def _linked_top(d: str) -> str | None:
    """The folder at or above ``d`` whose ``.git``, the nearest, is a file (``git worktree add``'s, or a submodule's);
    None when it is a folder, or there is none."""
    while True:
        git, up = os.path.join(d, ".git"), os.path.dirname(d)
        if os.path.lexists(git):
            return None if os.path.isdir(git) else d
        if up == d:
            return None
        d = up


def gh_exe() -> str | None:
    """The gh the archive's PR check runs, :func:`gh_on_path` (the tests' conftest makes it None)."""
    return gh_on_path()


def gh_on_path() -> str | None:
    """gh's absolute path from the PATH's absolute folders only, None when none holds it: never the working
    directory, the session's own folder, where shutil.which looks first on Windows (as brain.floor.git)."""
    exts = [e for e in os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if e] if os.name == "nt" else [""]
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if floor.whole(folder):
            for ext in exts:
                p = os.path.join(folder, "gh" + ext)
                if os.path.isfile(p) and os.access(p, os.X_OK):
                    return p
    return None


def _gh_run() -> tuple[float, dict]:
    """This guard run's gh budget: (its deadline on time.monotonic, the states GitHub gave so far), kept on the run's
    _Clock so that the archive gate and the archive case ask each PR once: GH_TOTAL_S from the first call, cut to
    GH_MARGIN_S before the call's soft deadline. Outside a guard run (a direct call), a fresh GH_TOTAL_S."""
    clock = getattr(_local, "clock", None)
    run = getattr(clock, "gh_run", None)
    if run is not None:
        return run
    total = GH_TOTAL_S
    if clock is not None:
        try:
            total = min(total, clock.start + clock.limit() - time.perf_counter() - GH_MARGIN_S)
        except Exception:  # noqa: BLE001 - a clock that cannot say leaves gh no time: the app's state stands
            total = 0.0
    run = (time.monotonic() + max(0.0, total), {})
    if clock is not None:
        clock.gh_run = run
    return run


def prs_open(prs) -> list[tuple[str, str, str]]:
    """The PRs of ``prs`` (the app file's (repo, number, state), :func:`brain.sessions.app_work`) still open: each the
    app holds neither merged nor closed, unless GitHub, asked with one bounded ``gh pr view``, answers MERGED or CLOSED.
    One guard run asks each PR once, every call within one deadline (:func:`_gh_run`); any failure keeps the app's
    state."""
    left = [p for p in prs if p[2] not in PR_DONE]
    exe = gh_exe() if left else None
    if not exe:
        return left
    deadline, seen = _gh_run()
    out = []
    for p in left:
        if (p[0], p[1]) not in seen:
            seen[(p[0], p[1])] = gh_pr_state(exe, p[0], p[1], deadline)
        if seen[(p[0], p[1])] not in PR_DONE:
            out.append(p)
    return out


def gh_pr_state(exe: str, repo: str, number: str, deadline: float) -> str:
    """The PR's state as GitHub gives it (OPEN, MERGED, CLOSED), '' when the repo or number is not one, the deadline
    is past, or gh fails, times out (GH_S at most) or answers anything but ``{"state": ...}`` with one of them."""
    left = min(GH_S, deadline - time.monotonic())
    if not GH_REPO.match(repo) or not (number.isascii() and number.isdigit()) or left <= 0:
        return ""
    env = {**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1"}
    import tempfile   # here: it imports random, which no guard hook needs at its start
    try:   # its answer in a file, never a pipe: a gh behind a .cmd shim would hold the pipe past the time out
        with tempfile.TemporaryFile() as out:
            p = subprocess.Popen([exe, "pr", "view", number, "--repo", repo, "--json", "state"], stdout=out,
                                 stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, env=env)
            try:
                code = p.wait(timeout=left)
            except BaseException:
                p.kill()
                raise
            out.seek(0)
            state = json.loads(out.read().decode("utf-8", "replace")).get("state") if code == 0 else None
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return ""
    return state if state in ("OPEN", "MERGED", "CLOSED") else ""


def folders_why(folders) -> str:
    """The first of ``folders`` :func:`folder_why` finds not clean, '' when none: every folder's git calls share one
    deadline, GIT_TOTAL_S from now."""
    import time
    deadline = time.monotonic() + GIT_TOTAL_S
    return next((why for why in (folder_why(f, deadline) for f in folders) if why), "")


def archive_ask(why: str) -> dict:
    """The hook's output for an archive_session call outside :func:`archive`'s cases: ask, the app's card, which no
    allow rule lifts."""
    cfg = config.load()
    reason = (f"{config.claude(cfg)['plugin']} guard: archive_session is left to {config.owner(cfg)}'s approval: "
              f"{why}. Without a card it passes only for "
              f"{CHAIN_BOUND if chain_scope() else ARCHIVE_BOUND}.")
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                   "permissionDecisionReason": " ".join(reason.split("\n"))}}


# The archive gate (wi-brain-archive-gate, opt-in: config.json guards.archive_waits): a session's archive by another
# session is refused while the target waits on the owner, whoever calls and whatever the case: a question at the end
# of its transcript with no answer from the owner since (brain.asks), a PR its app file holds neither merged nor closed
# and GitHub does not show merged or closed (prs_open), a DDR it asked still pending (the registered projects' records/ddr). Off by default: a patch release never newly
# refuses.
WAITS_KEY = "archive_waits"
WAITS_CHECK = "archive-waits"   # BRAIN_GUARD_ALLOW=owner:archive-waits lifts it, the owner's alone


def archive_waits_on(cfg=None) -> bool:
    """config.json's ``guards.archive_waits`` is true (off by default; an unreadable config.json leaves it off)."""
    try:
        cfg = cfg if cfg is not None else config.load()
        section = cfg.get("guards")
    except Exception:  # noqa: BLE001
        return False
    return isinstance(section, dict) and section.get(WAITS_KEY) is True


def _pending_ddrs_of(sid: str, host: str, unread: list | None = None) -> list[str]:
    """The DDRs the session (transcript ``sid`` or app id ``host``) asked that are still pending in the records of the
    registered projects (``records/ddr``, what ``brain queue`` lists): a file is parsed only when its bytes name one
    of the two ids. A file that cannot be read, or that names one and is no YAML, goes to ``unread``."""
    from . import projects
    roots = {p.root for p in projects.load().values()}
    files = (f for r in sorted(roots) for f in sorted((r / "records" / "ddr").glob("*.yaml")))
    found = [_pending_ddr(f, sid, host, unread) for f in files]
    return sorted({i for i in found if i})


def _pending_ddr(f, sid: str, host: str, unread: list | None = None) -> str:
    """The id of DDR file ``f`` when it is pending and was asked by ``sid`` or ``host``, else ''; parsed only when its
    bytes name one of them."""
    from yaml import YAMLError
    from . import graph
    keys = [k.encode("utf-8") for k in (sid, host) if k]
    try:
        if not any(k in f.read_bytes() for k in keys):
            return ""
        d = graph.load_yaml_file(f)
    except (OSError, ValueError, YAMLError) as exc:
        if unread is not None:
            unread.append(f"{f.name} ({type(exc).__name__})")
        return ""
    if not isinstance(d, dict) or d.get("status") != "pending":
        return ""
    asked = d.get("asked") if isinstance(d.get("asked"), dict) else {}
    mine = (sid and asked.get("by") == sid) or (host and asked.get("host_id") == host)
    return str(d.get("id") or f.stem) if mine else ""


def waits_of(target: str) -> list[str]:
    """What the session ``target`` waits on from the owner, one line each, [] when nothing (:func:`_waits_read`), read
    once per guard run."""
    return _once_a_run("waits", target, _waits_read)


def _once_a_run(what: str, target: str, read):
    """``read(target)``, once per guard run (kept on its _Clock, as :func:`_gh_run`): a gate's answer serves the chain
    case. What raised is not kept, so the next asks again."""
    clock = getattr(_local, "clock", None)
    if clock is None:
        return read(target)
    if not hasattr(clock, "answers"):
        clock.answers = {}
    if (what, target) not in clock.answers:
        _first_look(target)   # before the reading: what is written after it is seen by the chain case
        clock.answers[(what, target)] = read(target)
    return clock.answers[(what, target)]


def _ask_of(target: str) -> dict | None:
    """The question ``target``'s transcript still waits on (brain.asks.of_session, an ``offer`` included), read once
    per guard run."""
    from . import asks
    return _once_a_run("ask", target, asks.of_session)


def _ask_text(ask: dict, owner: str) -> str:
    """A question of brain.asks, as a refusal or a card says it."""
    from . import asks
    what = {"wrap-up": "the question of its wrap-up", "question": "its question tool, still open",
            "closing": "the question that ends its last message",
            "said": "a question in what it wrote"}.get(ask["kind"], "its question")
    return (f"{what}, « {asks.cut(ask['text'], 200)} » ({ask['at'][:16].replace('T', ' ')} UTC), has no answer from "
            f"{owner} since")


def _waits_read(target: str) -> list[str]:
    """:func:`waits_of`'s reading: the desktop app's own file (a PR it holds open confirmed with GitHub,
    :func:`prs_open`), the session's transcript and the registered projects' DDR records; none of them is a
    session-written cache."""
    from . import asks, sessions
    owner = config.name_of()
    sid, _ = asks.of_host(target)
    waits, unread = [], []
    ask = _ask_of(target)
    if ask and not ask.get("offer"):   # one above the archive button alone passes, named in the ledger (_passed_over)
        waits.append(_ask_text(ask, owner))
    work = sessions.app_work(target) or {"prs": []}
    open_prs = [f"{r or '?'}#{n or '?'}" for r, n, s in prs_open(work["prs"])]
    if open_prs:
        waits.append(f"its PR(s) {', '.join(open_prs[:5])} neither merged nor closed")
    ddrs = _pending_ddrs_of(sid, target, unread)
    if ddrs:
        waits.append(f"the DDR(s) it asked {', '.join(ddrs[:5])} still pending")
    if unread and not waits:   # never « nothing » from what was not read: the gate goes on, the chain case asks
        raise OSError(f"what {target} waits on cannot be read: {'; '.join(unread[:3])}")
    return waits


def archive_waits(payload: dict) -> str:
    """What the session an archive_session call targets waits on from the owner, '' when nothing (or when the target
    is no app id: the archive case says why), :func:`waits_of`'s."""
    from . import sessions
    target = (payload.get("tool_input") or {}).get("session_id")
    if not isinstance(target, str) or not sessions.HOST_RE.match(target.strip()):
        return ""
    target = target.strip()
    waits = waits_of(target)
    if not waits:
        return ""
    owner = config.name_of()
    return (f"{target} waits on {owner}: " + "; ".join(waits) + f". Relay it to {owner} and archive once it is "
            f"answered (an answer relayed by message clears its question at its next wrap-up), the PR merged or "
            f"closed, the DDR answered (brain queue lists them); or {owner} archives it in the app, or lifts this "
            f"check with {ALLOW_ENV}=owner:{WAITS_CHECK} (config.json guards.{WAITS_KEY} turns it off)")


# The leftovers gate (wi-brain-lot-leftovers-harvest, opt-in: config.json guards.archive_leftovers): a session's
# archive by another session is refused (refuse) or put to the owner's card (ask) while a note the target wrote leaves
# a point to no item (brain.leftovers: a Left, Not done, Follow-up or For whoever continues point that names no node
# of the registered stores, or a now point not ticked), whoever calls and whatever the case. Off by default: a patch
# release never newly refuses.
LEFTOVERS_KEY = "archive_leftovers"
LEFTOVERS_CHECK = "archive-leftovers"   # BRAIN_GUARD_ALLOW=owner:archive-leftovers lifts it, the owner's alone
LEFTOVERS_MODES = ("refuse", "ask")


def archive_leftovers_mode(cfg=None) -> str:
    """config.json's ``guards.archive_leftovers``: ``refuse`` or ``ask``; '' (off) by default, for any other value
    and when config.json cannot be read."""
    try:
        cfg = cfg if cfg is not None else config.load()
        section = cfg.get("guards")
    except Exception:  # noqa: BLE001
        return ""
    v = section.get(LEFTOVERS_KEY) if isinstance(section, dict) else None
    return v if v in LEFTOVERS_MODES else ""


def leftovers_of(target: str, note_s: float = HANDOVER_NOTE_S) -> tuple[int, str, str]:
    """What the session ``target``'s notes leave (:func:`_leftovers_read`), its hand-over note counted when it is
    ``note_s`` old at most; read once per guard run, an old note apart."""
    if note_s > HANDOVER_NOTE_S and handover_note(target, age_s=note_s) == handover_note(target):
        note_s = HANDOVER_NOTE_S   # no older note: the gate's answer holds
    return _once_a_run(f"leftovers {note_s}", target, lambda t: _leftovers_read(t, note_s))


def _leftovers_read(target: str, note_s: float = HANDOVER_NOTE_S) -> tuple[int, str, str]:
    """(how many points the notes the session ``target`` wrote leave to no item, the first named; the notes that cannot
    be read), (0, '', '') when nothing. A point that names only pull requests (``owner/repo#N``, or their address) is
    settled once GitHub, or this run's earlier answer, holds each merged or closed (:func:`prs_open`: one deadline for
    them and the target's own); without an answer it stays."""
    from . import leftovers
    lost, files = [], []
    try:
        files = leftovers.notes_of_session(target, strict=True)
    except (OSError, ValueError) as exc:   # its hand-over note is still read: the gate judges what it can
        lost.append(f"its transcript cannot be read ({type(exc).__name__})")
    own = handover_note(target, age_s=note_s)   # brain handover write's note: written by the command, in no Write call
    if own is not None and all(not _same(str(own), str(f)) for f in files):
        files.append(own)
    if not files:
        return 0, "", "; ".join(lost)
    notes = leftovers.check(files)
    unread = "; ".join([*lost, *(f"{Path(n.path).name}: {n.error}" for n in notes if n.error)])
    notes = [n for n in notes if not n.error]
    for n in notes:
        if n.unsaid:   # the gate goes on, as for a note it cannot read; the chain case asks
            lost = f"{Path(n.path).name}: « {n.unsaid[0]} » says something in no point"
            unread = f"{unread}; {lost}" if unread else lost
        n.points = [p for p in n.points if not (leftovers.names_only_prs(p) and
                                                not prs_open([(repo, number, "") for repo, number in p.prs]))]
    rep = leftovers.report(notes, now_open=True)
    left = rep["unresolved"] + rep["now"]
    return left, leftovers.summary(notes, now_open=True) if left else "", unread


def archive_leftovers(payload: dict) -> str:
    """What the notes the session an archive_session call targets wrote leave to no item, '' when nothing (no note,
    every point named, or a target that is no app id: the archive case says why). The notes are the files its
    transcript's Write calls created in a shared notes folder (brain.leftovers.notes_of_session); what exists is read
    from the registered stores' bytes, within the hook's deadline."""
    from . import sessions
    target = (payload.get("tool_input") or {}).get("session_id")
    if not isinstance(target, str) or not sessions.HOST_RE.match(target.strip()):
        return ""
    target = target.strip()
    n, text, _ = leftovers_of(target)   # a note it cannot read refuses nothing
    if not n:
        return ""
    owner = config.name_of()
    return (f"{target}'s note(s) leave {n} point(s) to no item: {text}. File each "
            f"(brain item add, brain lesson add, brain decision ask) and name its id in the point, tick a now point "
            f"[x] once handled, or write none (brain leftovers check --session {target} lists them, --draft drafts "
            f"the items); or {owner} archives it in the app, or lifts this check with "
            f"{ALLOW_ENV}=owner:{LEFTOVERS_CHECK} (config.json guards.{LEFTOVERS_KEY} turns it off)")


def _leftovers_gate(payload: dict, ok: set[str], stdout) -> int | None:
    """The leftovers gate in the hook (config.json guards.archive_leftovers): the hook's exit once it refused or
    asked, None when the call goes on to the archive case (off, nothing left, an error, or the owner's override,
    logged)."""
    mode = archive_leftovers_mode()
    if not mode:
        return None
    try:
        t = time.perf_counter()
        left = archive_leftovers(payload)
        _step(LEFTOVERS_CHECK, t)
    except Exception as exc:   # an error is no refusal: the archive case still bounds the call
        _log("owner", exc)
        return None
    if not left:
        return None
    if "owner" in ok or f"owner:{LEFTOVERS_CHECK}" in ok:
        _record(payload, "owner", LEFTOVERS_CHECK, "overridden", left, case="leftovers")
        return None
    decision = "ask" if mode == "ask" else "deny"
    what = "left to the owner's card" if decision == "ask" else "refused"
    reason = f"{config.claude(config.load())['plugin']} guard: archive_session {what}: {left}."
    if decision == "ask":   # the card is the owner's only look: what the archive case would say goes with it
        try:
            case, why = archive(payload)
        except Exception as exc:  # noqa: BLE001
            _log("owner", exc)
            case, why = None, "the session tree, the session's work or the ledger could not be read"
        if not case:
            reason += f" The archive case asks too: {why}."
    clock = getattr(_local, "clock", None)
    if clock is not None and decision == "deny":   # decided: a deadline passing during the ledger's write still refuses
        clock.refused = f"archive_session refused: {left}"
    try:   # a refusal the ledger does not take is still a refusal
        _record(payload, "owner", LEFTOVERS_CHECK, LOGGED.get(decision, "denied"), left, case="leftovers")
    except Exception as exc:  # noqa: BLE001
        _log("owner", exc)
    return _emit(stdout, decision, reason)


# A case of set_remote_control's three exceptions -> the catalogue's gesture whose level says who confirms it
# (brain.automation.enforce): the off before an archive is the archive's, a hand-over's on and off the hand-over's.
RC_GESTURES = {"archive": "session-archive", "handover-on": "handover-remote-control",
               "handover-off": "handover-remote-control"}
LOGGED = {"allow": "allowed", "ask": "asked"}   # enforce's decision inside the conditions -> the ledger's


def _emit(stdout, decision: str, reason: str) -> int:
    """The hook's output: permissionDecision ``decision`` (deny, ask or allow) with ``reason`` on one line; 0."""
    (stdout or sys.stdout).write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": decision,
        "permissionDecisionReason": " ".join(reason.split("\n"))}}) + "\n")
    return 0


def _level_refusal(why: str) -> str:
    """A refusal by a gesture's automation level (manual, or ask in a mode with no card): what the session does
    instead (the owner's gesture, recorded on its item)."""
    cfg = config.load()
    return (f"{config.claude(cfg)['plugin']} guard: {why}. It is {config.owner(cfg)}'s to do: record it on its item "
            "(props.external_blocker) with the call; raising the level is theirs (config.json automation, "
            "docs/automation.md).")


def _is_usage_allow(target) -> bool:
    """Whether ``target`` says what the usage governor lifts: its override file, or what this machine keeps of the
    account's lift (brain.governor.owners_file)."""
    from . import governor
    return governor.owners_file(target)


def _usage_override(cmds, shell: str) -> str | None:
    """What lifts the usage governor for a session by its file: a shell write into it (brain usage allow itself is a
    gesture of brain.gestures, judged before)."""
    for what, target in shell_writes(cmds, shell):
        if not isinstance(target, Unresolved) and _is_usage_allow(target):
            return f"{what} into {target}"
    return None


NTFS_STREAM = lazyre.compile(r"(?<=[^\\/:]):[^\\/]*$")   # file.json::$DATA, file.json:name: the file itself on NTFS


def _real(target) -> str:
    """A path as the file system resolves it: its NTFS stream suffix dropped, links followed, case folded."""
    text = NTFS_STREAM.sub("", str(target)) if os.name == "nt" else str(target)
    return os.path.normcase(floor.resolve(text))   # a network path as written (round 8 #2)


def _is_roots(target) -> bool:
    """Whether ``target`` is the file of the chain roots the owner marked (roots_file), or the folder that holds it (a
    copy, move, link or removal into or of it): any spelling the file system resolves to them (review of the PR)."""
    return _real(target) in (_real(roots_file()), _real(roots_file().parent))


def _is_pushback(target) -> bool:
    """Whether ``target`` is this machine's switch of the push-back (brain.pushback.state_file), or the folder that
    holds it, by any spelling, as :func:`_is_roots` reads the chain roots."""
    f = paths.pushback_file()   # not brain.pushback, which imports the card's reader: this runs on every tool call
    return _real(target) in (_real(f), _real(f.parent))


def _pushback_write(cmds, shell: str) -> str | None:
    """A shell write into the push-back's switch or its folder (brain owner pushback itself is a gesture of
    brain.gestures, judged before)."""
    return next((f"{what} into {target}" for what, target in shell_writes(cmds, shell) if _is_pushback(target)), None)


def _pushback_refusal(what: str):
    return ("profile", f"{what} refused: it is this machine's switch of the push-back; brain owner pushback is "
                       f"{config.owner_of()}'s, in their own terminal", None)


APP_FILES_TEXT = lazyre.compile(r"(?i)(?:^|[\\/])claude-code-sessions(?:[\\/]|$)|(?:^|[\\/])sessions-app\.json$|"
                                r"(?:^|[\\/])\.claude[\\/]projects[\\/][^\\/]+[\\/](?:[^\\/]+[\\/]subagents[\\/])?"
                                r"[^\\/]+\.jsonl$")


def _under(real: str, root: str) -> bool:
    return real == root or real.startswith(root.rstrip("\\/") + os.sep)


def _app_paths() -> tuple[list[str], list[str]]:
    """(the folders of the desktop app's session files, the transcripts' folder), resolved: each account's
    Claude-Data/<account>/claude-code-sessions, and <claude home>/projects."""
    from . import permissions
    base = os.environ.get("LOCALAPPDATA")
    roots = [_real(r) for r in (Path(base) / "Claude-Data").glob("*/claude-code-sessions")] if base else []
    return roots, [_real(permissions.claude_home() / "projects")]


def app_files(target) -> bool:
    """Whether ``target`` is one of the desktop app's session files, or a folder that holds them (each account's
    claude-code-sessions and what it holds, any account folder, existing or new, Claude-Data), a session's transcript
    (a .jsonl of <claude home>/projects/<project>/, or of a session's subagents/, whose tail says whether its turn is
    finished) or a folder that would hold one (:func:`_transcript_place`), or
    the guards' index of the app's files (sessions.app_cache), as written or as the file system resolves it, or a hard
    link to one of them (F7 of the archive case's review): the guards read them to judge Remote Control and
    archive_session, which the owner's allow rules no longer ask, so a session may not write them; the app and Claude
    Code write them themselves, no tool call. A project's memory beside the transcripts stays writable. Like the chain
    roots' file, it holds against a mistake: a script that writes them, or a path built at run time, is out of the
    guard's reach."""
    from . import sessions
    if APP_FILES_TEXT.search(str(target)):
        return True
    real = _real(target)
    cache = _real(sessions.app_cache())
    roots, projects = _app_paths()
    base = os.environ.get("LOCALAPPDATA")
    data = _real(Path(base) / "Claude-Data") if base else ""
    # Claude-Data itself and any account folder in it, one that exists or a new one: a folder copied there would hold
    # a claude-code-sessions the app's glob reads (round 2 of the review)
    if real == cache or (data and real in (data, os.path.join(data, os.path.basename(real)))) or \
            any(_under(real, r) for r in roots):
        return True
    if any(_transcript_place(real, p) for p in projects):
        return True
    return _linked(real, cache, roots, projects)


def _transcript_place(real: str, projects: str) -> bool:
    """Whether a write at ``real`` may put a transcript where the guards read one, under the transcripts' folder
    ``projects``: that folder, a project's folder, what a project's folder holds (a session's transcript, its folder)
    but its memory, a session's subagents/ and what it holds, or any .jsonl; a folder copied or moved there brings the
    .jsonl it holds (round 2 of the review). A session's tool results and workflow scripts deeper down stay writable."""
    if not _under(real, projects):
        return False
    if real.endswith(".jsonl"):
        return True
    parts = [p for p in os.path.relpath(real, projects).split(os.sep) if p not in ("", ".")]
    return len(parts) <= 1 or (len(parts) == 2 and parts[1] != "memory") or (len(parts) >= 3 and parts[2] == "subagents")


def _linked(real: str, cache: str, roots: list[str], projects: list[str]) -> bool:
    """Whether the file ``real`` is a hard link (more than one name) to the cache, an app file or a transcript."""
    try:
        if os.stat(real).st_nlink < 2:
            return False
    except (OSError, ValueError):
        return False
    files = [cache, *(str(f) for r in roots for f in Path(r).rglob("*.json")),
             *(str(f) for r in projects for f in Path(r).rglob("*.jsonl"))]   # subagents/ included
    for f in files:
        try:
            if os.path.samefile(real, f):
                return True
        except (OSError, ValueError):
            continue
    return False


def _core_key() -> str:
    """The core plugin as Claude Code's settings name it (``<plugin>@<marketplace>``, config.json adapters.claude)."""
    names = config.claude(config.load())
    return f"{names['plugin']}@{names['marketplace']}"


def _plugin_off(before: str, after: str) -> bool:
    """Whether an edit of a settings file disables the core plugin (enabledPlugins sets it false) where it did not:
    the guards' hooks would not run in later sessions, and the allow rules they bound would pass unguarded (round 2 of
    the review of wi-brain-coordinator-handover-no-prompt; under owner_strict, as GUARD_OFF). A text that is not JSON
    disables it when it names enabledPlugins and the plugin with false, fail closed."""
    key = _core_key()

    def off(text: str) -> bool:
        try:
            data = json.loads(text)
        except ValueError:
            t = floor.unspelled(text)
            return bool(re.search(r"enabledPlugins", t, re.I) and re.search(re.escape(key) + r"\W*:\s*false", t, re.I))
        plugins = data.get("enabledPlugins") if isinstance(data, dict) else None
        return isinstance(plugins, dict) and plugins.get(key) is False
    return off(after) and not off(before)


PLUGIN_OFF_VERBS = ("disable", "uninstall", "remove", "rm")


def _plugin_off_command(command: str, cmds, shell: str) -> str | None:
    """A shell call that disables the core plugin: claude plugin disable|uninstall of it (any scope), or a write into
    Claude Code's settings that names enabledPlugins (:func:`_override`)."""
    plugin = _core_key().split("@")[0]
    for words, _, _, _ in actions(cmds, shell, command=command):
        if _prog(words[0]) != "claude":
            continue
        args = words[1:]
        at = next((k for k, a in enumerate(args) if a in ("plugin", "plugins")), None)
        if at is not None and len(args) > at + 1 and args[at + 1] in PLUGIN_OFF_VERBS and \
                any(a == plugin or a.startswith(plugin + "@") for a in args[at + 2:]):
            return f"claude plugin {args[at + 1]} {plugin}"
    if re.search(r"enabledPlugins", floor.unspelled(command), re.I):
        return _override(command, cmds, shell, env=r"enabledPlugins")
    return None


def _app_override(cmds, shell: str) -> str | None:
    """A shell write into the desktop app's session files or the guards' index of them (:func:`app_files`)."""
    for what, target in shell_writes(cmds, shell):
        if app_files(target):
            return f"{what} into {target}"
    return None


_INTERPRETER = lazyre.compile(r"^(?:python[0-9.]*w?|pythonw|py|pypy[0-9.]*|ipython[0-9.]*|bash|sh|zsh|dash|pwsh"
                              r"|powershell|cmd|uv|uvx|pipx|xargs)(?:\.exe)?$")
_PYTHON = lazyre.compile(r"^(?:python[0-9.]*w?|pythonw|py|pypy[0-9.]*|ipython[0-9.]*)(?:\.exe)?$")
_HOOK_FILE = lazyre.compile(r"^midsession\.(?:py|sh)$")
_HOOK_CODE = lazyre.compile(r"(?<![\w])(?:brain\.)?midsession(?![\w.])|\bauto_root\b|\bhook_main\b|brain\.midsession\b")


def _root_hook(low: list[str]) -> bool:
    """Whether a simple command runs the chain root's hook entry (wi-brain-handover-auto-root): an interpreter
    (python, bash, cmd, a wrapper) given a file named midsession.py or .sh, ``-m brain.midsession``, or Python code
    (a -c word) that imports or calls it. Reading or testing it (grep, cat, pytest -k auto_root) is not. It holds
    against a mistake: a renamed copy or code built at run time is a script calling the engine, out of its reach."""
    if not low:
        return False
    prog = re.split(r"[\\/]", low[0])[-1]
    if not (_INTERPRETER.match(prog) or prog in (".", "source")):
        return False
    python = any(_PYTHON.match(re.split(r"[\\/]", w)[-1]) for w in low)
    return any(_hook_word(low, i, python) for i in range(1, len(low)))


def _hook_word(low: list[str], i: int, python: bool) -> bool:
    """Whether the word ``low[i]`` names the hook's entry: a path to it (no space: not a -c's code), its module after
    -m, or Python code after -c that imports or calls it."""
    w = low[i]
    if not any(c.isspace() for c in w) and _HOOK_FILE.match(re.split(r"[\\/]", w)[-1]):
        return True
    module = w[2:] if w.startswith("-m") and len(w) > 2 else (low[i + 1] if w == "-m" and i + 1 < len(low) else "")
    return module in ("brain.midsession", "brain.succession") or (python and low[i - 1] == "-c" and
                                                                   bool(_HOOK_CODE.search(w)))


def _root_override(cmds, shell: str) -> str | None:
    """What marks a chain root for a session (wi-brain-handover-command) but brain handover root itself (a loose
    gesture of brain.gestures: any command whose words hold ``handover`` then ``root`` or a word the guard cannot
    resolve, whatever runs it, judged before): the hook entry that marks a root at a first prompt (midsession.py,
    brain.midsession, brain.succession.auto_root: wi-brain-handover-auto-root) run by an interpreter; or a shell write
    into its file or the folder that holds it."""
    for words, _, _, _ in actions(cmds, shell):
        low = [w.lower() for w in words]
        if _root_hook(low):
            return "the chain root's hook entry (midsession.py) run by hand"
    for what, target in shell_writes(cmds, shell):
        if _is_roots(target):   # an unresolved target counts by its folder: a write judged in the marks' folder
            return f"{what} into {target}"
    return None


def _request(category: str, what: str, top, shell: str, cwd: str = "") -> dict:
    """The action put to the owner: its category, what it is, and the exact command with its folder: the outermost
    command that holds it (``top``: words and folder), quoted for the session's shell, or the call's whole text."""
    if isinstance(top, str):
        command, cwd = top, cwd or os.getcwd()
    else:
        words, cwd = top
        command = _quote(words, shell)
    return {"ref": _ref(f"{shell}\0{cwd}\0{command}"), "category": category, "what": what, "command": command,
            "cwd": os.path.abspath(cwd), "shell": shell}


def _ref(key: str) -> str:
    """guard- and 10 hex digits of the action's SHA-1: the same action refused again keeps its ref."""
    import hashlib  # here, not at the top: it loads OpenSSL, ~10 ms of a hook that refuses nothing
    return "guard-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]


def _quote(words: list[str], shell: str) -> str:
    if shell == "powershell":
        return " ".join(w if re.fullmatch(r"[\w./:\\=+,@%-]+", w) else "'" + w.replace("'", "''") + "'"
                        for w in words)
    return shlex.join(words)


CLAUDE_WORD = lazyre.compile(r"(?i)claude")


def check_owner(tool: str, inp: dict, cmds, cwd: str, powershell: bool = False, command: str = ""):
    """(category, reason, request) for a call that does what only the owner does, else None: a command of a
    never-grantable category, a file that starts something on its own (scheduled), the scheduled-tasks tools, or the
    guards' override set for later sessions, the usage allow file, the chain roots and the desktop app's session files
    (check override), this machine's switch of the push-back (check profile). The reasons name the owner (config.owner_of)."""
    shell = "powershell" if powershell else "bash"
    if tool in EDIT_TOOLS:
        target = _edit_target(inp, tool, cwd)
        text = floor.unspelled(_edit_text(inp))   # JSON's \u escapes decoded: a settings key as Claude Code reads it
        override_file = bool(target) and _override_file(target)
        before, after = _edit_result(inp, tool, target) if override_file else ("", "")   # the file the edit leaves
        if override_file and (re.search(ALLOW_ENV, text, re.I) or _introduced(ALLOW_ENV, before, after)):
            return ("override", f"{tool} refused: it writes {ALLOW_ENV} into {target}; the override is "
                                f"{config.owner_of()}'s", None)
        off = (re.search(GUARD_OFF, text, re.I) and re.search(GUARD_OFF, text, re.I).group(0)
               or _introduced(GUARD_OFF, before, after)) if override_file else ""
        if off and gestures.strict():
            return ("override", f"{tool} refused: it writes {off} into {target}, which turns the guards "
                                f"off for later sessions; that is {config.owner_of()}'s", None)
        if override_file and gestures.strict() and _plugin_off(before, after):
            return ("override", f"{tool} refused: it disables the {_core_key()} plugin in {target}, which turns the "
                                f"guards off for later sessions; that is {config.owner_of()}'s", None)
        if target and _is_usage_allow(target):
            return ("override", f"{tool} refused: {target} lifts the usage guard; brain usage allow is "
                                f"{config.owner_of()}'s, in their own terminal", None)
        raw = tool_path(inp.get(EDIT_TOOLS[tool]), cwd)   # as written: a link before a .. is followed
        if target and (_is_roots(target) or _is_roots(raw)):
            return ("override", f"{tool} refused: {target} marks the coordinators' chain roots; brain handover root "
                                f"is {config.owner_of()}'s, in their own terminal", None)
        if target and (_is_pushback(target) or _is_pushback(raw)):
            return _pushback_refusal(f"{tool} {target}")
        if target and (app_files(target) or app_files(raw)):
            return ("override", f"{tool} refused: {target} is the desktop app's session files (or the guards' index of "
                                "them), which the guards read to let Remote Control and archive_session through; the "
                                "app writes them, a session writes none", None)
        if target and _autostart(target) and "scheduled" in owner_categories():
            req = {"ref": _ref(f"{tool}\0{target}"), "category": "scheduled", "what": f"{tool} {target}",
                   "command": None, "cwd": cwd, "shell": None}
            return "scheduled", (f"{tool} refused: {target} starts a program on its own (a new scheduled task or "
                                 f"service is {config.owner_of()}'s alone); write it elsewhere and ask them to "
                                 "install it"), req
        return None
    if SCHEDULED_TOOL.match(tool):
        what = f"{tool} {json.dumps(inp, ensure_ascii=False)[:300]}"
        req = {"ref": _ref(what), "category": "scheduled", "what": what, "command": None, "cwd": cwd, "shell": None}
        return "scheduled", f"{tool} refused: a new scheduled task is {config.owner_of()}'s alone", req
    if session_setting(tool, inp):
        return check_session_settings(tool, inp, cwd)
    if not cmds:
        return None
    sub = "ps" if powershell else "bash"
    what = _override(command, cmds, sub)
    if what:
        return ("override", f"{what} refused: the guards' override is {config.owner_of()}'s, set in Claude Code's "
                            "environment", None)
    what = _override(command, cmds, sub, env=GUARD_OFF) if re.search(GUARD_OFF, command, re.I) else None
    if what and gestures.strict():
        return ("override", f"{what} refused: it turns the guards off for later sessions; that is "
                            f"{config.owner_of()}'s", None)
    what = _plugin_off_command(command, cmds, sub) if gestures.strict() else None
    if what:
        return ("override", f"{what} refused: it disables the {_core_key()} plugin, which turns the guards off for "
                            f"later sessions; that is {config.owner_of()}'s", None)
    cleared = gestures.clears_marker(command)   # cheap: read only when the call names a marker
    if cleared and gestures.wide_matching():   # guards.gestures_wide: the gestures' own check reads these markers
        return ("override", f"{cleared!r} refused: it clears an agent session's marker "
                            f"({', '.join(gestures.AGENT_ENV)}), which the owner's gestures read to refuse themselves "
                            f"in a session; that is {config.owner_of()}'s (config.json guards.gestures_wide)", None)
    cats = owner_categories()
    for words, _, sh, top in actions(cmds, sub, command=command):
        g = gestures.match(words)
        if g is None or (g.guard == "strict" and not gestures.strict()):
            continue
        remote = " over ssh" if sh == "ssh" else ""
        if g.category in cats:
            why = cats[g.category].get("why") or f"{g.category} is in the never-grantable list"
            return (g.category, f"{g.name} ({g.why}){remote} refused: {g.category} is {config.owner_of()}'s alone "
                                f"({why.rstrip('.')})", _request(g.category, g.name + remote, top, shell, cwd))
        return (g.category, f"{g.name}{remote} refused: {g.why}; it is {config.owner_of()}'s, in their own terminal "
                            "(brain.gestures)", None)
    what = _usage_override(cmds, sub)
    if what:
        return ("override", f"{what} refused: it lifts the usage guard (brain.governor), which is "
                            f"{config.owner_of()}'s to do in their own terminal", None)
    what = _root_override(cmds, sub)
    if what:
        return ("override", f"{what} refused: it marks a coordinators' chain root, which lets a session switch "
                            f"Remote Control; that mark is {config.owner_of()}'s, in their own terminal", None)
    what = _app_override(cmds, sub)
    if what:
        return ("override", f"{what} refused: the desktop app writes its session files, which the guards read to let "
                            f"Remote Control and archive_session through; a session writes none", None)
    what = _pushback_write(cmds, sub)
    if what:
        return _pushback_refusal(what)

    def refusal(cat, what, top, remote=""):
        why = cats[cat].get("why") or f"{cat} is in the never-grantable list"
        return (cat, f"{what}{remote} refused: {cat} is {config.owner_of()}'s alone ({why.rstrip('.')})",
                _request(cat, what + remote, top, shell, cwd))
    if CLAUDE_WORD.search(re.sub(r"[\\`^]\r?\n|['\"`\\^]", "", command)) and "security-settings" in cats:
        from . import sessionflags   # a session started with fewer guards (T53): read only for a call that names claude
        for words, d, sh, top in actions(cmds, sub, command=command):
            fewer = sessionflags.why(_prog(words[0]), words[1:], command,
                                     lambda v, d=d, sh=sh: "" if sh == "ssh" else _path(v, d))
            if fewer:
                return refusal(sessionflags.CATEGORY, f"claude started with fewer guards than this session, {fewer},",
                               top, " over ssh" if sh == "ssh" else "")
    for words, d, sh, top in actions(cmds, sub, command=command):
        if "--help" in words[1:] or "/?" in words[1:]:
            continue
        hit = _owner_command(words, d, sh, command)
        hit = hit if hit and hit[0] in cats else _deny_rules(words, cats)
        if hit:
            return refusal(*hit, top, " over ssh" if sh == "ssh" else "")
    if "scheduled" in cats:
        for what, target in shell_writes(cmds, sub):
            if _autostart(target):
                return refusal("scheduled", f"{what} into {target} (it starts a program on its own)", command)
    return None


# --- power and cluster ---------------------------------------------------------------------------------------------

BRAIN_NAMESPACE = "brain"   # the Brain's own namespace at the cluster (spec-brain-deployment-topology 3.4)
BRAIN_APP = lazyre.compile(r"^(?:[\w.-]+/)?brain(?:-[\w.-]+)?$")   # the Brain's own ArgoCD applications
KUBECTL = {"kubectl", "kubecolor", "oc"}
K_VALUES = {"-n", "--namespace", "--context", "--kubeconfig", "--cluster", "--user", "-s", "--server", "--token",
            "--as", "--as-group", "--as-uid", "--request-timeout", "--certificate-authority", "--client-certificate",
            "--client-key", "--tls-server-name", "--cache-dir", "-v", "--v", "--profile", "--profile-output", "-o",
            "--output", "-l", "--selector", "-c", "--container", "-f", "--filename", "-k", "--kustomize", "-p",
            "--patch", "--patch-file", "--type", "--replicas", "--field-selector", "--for", "--timeout", "--image",
            "--port", "--overrides", "--field-manager", "--subresource", "--template", "--sort-by", "--grace-period",
            "--target-port", "--name", "--resource-version", "--current-replicas", "--from-literal", "--from-file",
            "--from-env-file", "--env", "-e", "--labels", "-L", "--restart", "--serviceaccount", "--to-revision",
            "--min", "--max", "--cpu-percent", "--protocol", "--selector-labels", "--cascade", "--pod-running-timeout"}
K_READS = {"get", "describe", "logs", "log", "top", "explain", "api-resources", "api-versions", "version",
           "cluster-info", "config", "diff", "wait", "events", "kustomize", "completion", "help", "options", "proxy",
           "port-forward", "plugin"}
K_WRITES = {"apply", "create", "delete", "edit", "patch", "replace", "scale", "autoscale", "rollout", "set", "label",
            "annotate", "expose", "run", "exec", "attach", "cp", "debug"}
K_NODE = {"cordon", "uncordon", "drain", "taint"}
CLUSTER_KINDS = {"node", "namespace", "clusterrole", "clusterrolebinding", "customresourcedefinition",
                 "persistentvolume", "storageclass", "priorityclass", "ingressclass", "runtimeclass",
                 "validatingwebhookconfiguration", "mutatingwebhookconfiguration", "validatingadmissionpolicy",
                 "validatingadmissionpolicybinding", "apiservice", "csidriver", "csinode", "volumeattachment",
                 "certificatesigningrequest", "clusterissuer", "podsecuritypolicy", "flowschema",
                 "prioritylevelconfiguration", "volumesnapshotclass"}
# The kinds a write in the brain namespace may name: the namespaced ones the guard knows (an unknown kind, a CRD's
# GatewayClass say, may be cluster-scoped and is refused).
NAMESPACED = {"pod", "deployment", "replicaset", "statefulset", "daemonset", "job", "cronjob", "service", "configmap",
              "secret", "serviceaccount", "role", "rolebinding", "persistentvolumeclaim", "ingress", "networkpolicy",
              "resourcequota", "limitrange", "horizontalpodautoscaler", "poddisruptionbudget", "lease", "endpoints",
              "endpointslice", "event", "controllerrevision", "podtemplate", "replicationcontroller", "certificate",
              "issuer", "servicemonitor", "podmonitor", "prometheusrule"}
K_SHORT = {"no": "node", "ns": "namespace", "crd": "customresourcedefinition", "crds": "customresourcedefinition",
           "pv": "persistentvolume", "sc": "storageclass", "pc": "priorityclass", "csr": "certificatesigningrequest",
           "po": "pod", "deploy": "deployment", "rs": "replicaset", "sts": "statefulset", "ds": "daemonset",
           "cj": "cronjob", "svc": "service", "cm": "configmap", "sa": "serviceaccount",
           "pvc": "persistentvolumeclaim", "ing": "ingress", "netpol": "networkpolicy", "quota": "resourcequota",
           "limits": "limitrange", "hpa": "horizontalpodautoscaler", "pdb": "poddisruptionbudget", "ep": "endpoints",
           "ev": "event", "rc": "replicationcontroller", "cert": "certificate", "certs": "certificate"}
K_TYPED = {"delete", "edit", "patch", "label", "annotate", "scale", "autoscale", "expose", "create", "set", "rollout"}
K_READ_PLUGINS = {"krew", "tree", "neat", "images", "resource-capacity", "who-can", "access-matrix"}
H_WRITES = {"install", "upgrade", "uninstall", "delete", "del", "un", "rollback", "test"}
H_VERBS = H_WRITES | {"list", "ls", "get", "history", "hist", "status", "template", "show", "search", "repo", "pull",
                      "push", "package", "lint", "dependency", "dep", "plugin", "registry", "env", "version",
                      "verify", "completion", "create"}
ARGO_VALUES = {"--server", "--auth-token", "-l", "--selector", "-p", "--parameter", "--revision", "--app-namespace",
               "-N", "-o", "--output", "--config", "--context", "--project", "--dest-namespace", "--dest-server",
               "--repo", "--path", "--sync-policy", "--timeout", "--resource", "--label", "--port-forward-namespace",
               "--grpc-web-root-path", "--header", "-H", "--kube-context"}
NODE_CLI_READS = {"status", "events", "history", "help", "version", "completion"}   # a node CLI's verbs that only read
NODE_CLI_CACHE = "node-clis.txt"   # <BRAIN_HOME>/cache/: config.json's power.node_clis, for guard.sh's pre-filter
NODE_CLI_FORMAT = "#brain.node-clis/v1"   # its line 2 (line 1 the alternation, which guard.sh before 0.3.2 reads)
PROGRAM = lazyre.compile(r"^[a-z0-9][a-z0-9._-]*$")   # a program's name as power.node_clis and node_services give it
NODE_POWER = lazyre.compile(r"(?i)(?:^|[\\/.])(?:sigma_node_power|forge_boot|pxe_router)(?:\.py)?$|(?:^|\.)node_power\b")
NODE_SCRIPTS = {"k3s-killall.sh", "k3s-uninstall.sh", "k3s-agent-uninstall.sh"}
NODE_SERVICES = {"k3s", "k3s-agent", "kubelet"}   # and config.json's power.node_services
WAKE = {"wakeonlan", "wol", "etherwake", "ether-wake", "wakemeonlan", "mc-wol", "wolcmd", "send-wol",
        "invoke-wakeonlan", "send-wakeonlan"}
MAGIC = lazyre.compile(r"(?i)send_magic_packet\s*\(|\b(?:from|import)\s+wakeonlan\b|(?:0x)?ff['\"]?\s*\)?\s*\*\s*6\b|"
                       r"\b255\s*\]?\s*\)?\s*\*\s*6\b")   # b'\xff'*6, [byte[]](,0xFF * 6), bytes([255]*6)
POWER_VERBS = {"poweroff", "reboot", "halt", "suspend", "hibernate", "hybrid-sleep", "suspend-then-hibernate",
               "kexec", "soft-reboot", "sleep", "emergency", "rescue"}
POWER_TARGETS = lazyre.compile(r"(?i)^(?:poweroff|reboot|halt|suspend|hibernate|hybrid-sleep|sleep|kexec|rescue|"
                               r"emergency|suspend-then-hibernate|soft-reboot)\.target$")
WIN_POWER = lazyre.compile(r"(?i)\bWin32Shutdown(?:Tracker)?\b|\bSetSuspendState\b|\bExitWindowsEx\b|"
                           r"\bInitiateSystemShutdown")
BOT = lazyre.compile(r"(?:^|[\s=:\"'{,])/power(?:@\w+)?(?!\s+(?:\w+\s+)?status\b)(?:$|[\s\"',}])")   # /power status reads
BOT_SENDERS = HTTP | {"telegram-send", "tg", "telegram"}


def node_tools() -> dict[str, frozenset[str]]:
    """The owner's platform as the power guard knows it by name, config.json's ``power`` (none by default), read at
    each call: ``node_clis``, the node lifecycle CLIs whose every verb but NODE_CLI_READS acts on a node (one named
    kubectl-<name> is a kubectl plugin, kubectl <name> too), and ``node_services``, the node agents' services that
    stopping acts on a node; lower-cased, names of PROGRAM only. The CLIs are kept in <BRAIN_HOME>/cache/node-clis.txt,
    which guard.sh's pre-filter reads (it cannot find config.json: the plugin runs from a cached copy)."""
    data = config.load().data
    power = data.get("power") if isinstance(data.get("power"), dict) else {}
    out = {k: frozenset(n.lower() for n in (power.get(k) if isinstance(power.get(k), list) else [])
                        if isinstance(n, str) and PROGRAM.match(n.lower()))
           for k in ("node_clis", "node_services")}
    line = "|".join(sorted(n.replace(".", "\\.") for n in out["node_clis"]))   # a bash regular expression
    cache = paths.brain_home() / "cache" / NODE_CLI_CACHE
    try:
        text = line + "\n" + NODE_CLI_FORMAT + "\n"
        if not cache.is_file() or cache.read_text(encoding="utf-8") != text:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(text, encoding="utf-8", newline="\n")
    except OSError:
        pass
    return out


def _kube(args: list[str]):
    """(verb, its positionals, {option: [values]}) of a kubectl command; the words after -- are dropped."""
    verb, pos, opts, i = None, [], {}, 0
    while i < len(args):
        a = args[i]
        if a == "--":
            break
        if a.startswith("--"):
            name, eq, val = a.partition("=")
        elif a.startswith("-") and len(a) > 1:
            name, eq, val = a[:2], "", a[2:].removeprefix("=")
        else:
            name = None
        if name is None and verb is None:
            verb = a
        elif name is None:
            pos.append(a)
        else:
            if not eq and not val and name in K_VALUES and i + 1 < len(args):
                i, val = i + 1, args[i + 1]
            opts.setdefault(name, []).append(val)
        i += 1
    return verb, pos, opts


def _kind(t: str) -> str:
    """A kind as a write names it (nodes, no, deploy, ClusterIssuer, gatewayclasses.gateway.networking.k8s.io): its
    singular lower-case name."""
    t = t.lower().split(".")[0]
    t = K_SHORT.get(t, t)
    known = CLUSTER_KINDS | NAMESPACED
    for cand in (t, t[:-3] + "y" if t.endswith("ies") else "", t[:-1] if t.endswith("s") else "",
                 t[:-2] if t.endswith("es") else ""):
        if cand in known:
            return cand
    return t


def _cluster_kind(t: str) -> bool:
    return _kind(t) in CLUSTER_KINDS


def _kind_refusal(t: str) -> str | None:
    """Why a write that names kind ``t`` leaves the brain namespace: a cluster-scoped kind, or one the guard does not
    know as namespaced; None for a namespaced one."""
    k = _kind(t)
    if k in CLUSTER_KINDS:
        return f"{t} is cluster-scoped"
    return None if k in NAMESPACED else f"{t} is a kind the guard does not know as namespaced"


def _objects(doc) -> list[dict]:
    if not isinstance(doc, dict):
        return []
    if str(doc.get("kind", "")).endswith("List") and isinstance(doc.get("items"), list):
        return [o for item in doc["items"] for o in _objects(item)]
    return [doc]


def _manifests(names: list[str], cwd: str, shell: str, recursive: bool,
               written=frozenset()) -> tuple[list[dict], str | None]:
    """The objects of the local manifests -f names (files, folders, comma lists), or ([], what cannot be read: stdin,
    a URL, a missing file, a remote one, one the same command writes first (``written``: normcased paths), more than
    200 files, YAML that does not parse, a folder that cannot be listed)."""
    out = []
    for name in (p for n in names for p in n.split(",")):
        if name == "-" or "://" in name or shell == "ssh":
            return [], name
        try:
            path = _path(name, cwd)
            key = os.path.normcase(path)
            if any(w == key or w.startswith(key + os.sep) or key.startswith(w + os.sep) for w in written):
                return [], f"{name} (this command writes it first)"
            if os.path.isdir(path):
                walk = os.walk(path) if recursive else [(path, [], os.listdir(path))]
                files = sorted(os.path.join(d, f) for d, _, fs in walk for f in fs
                               if f.lower().endswith((".yaml", ".yml", ".json")))
            else:
                files = [path] if os.path.isfile(path) else []
            if not files or len(files) > 200:
                return [], name
            for f in files:
                if os.path.getsize(f) > MAX_FILE:
                    return [], name
                with open(f, encoding="utf-8", errors="replace") as fh:
                    docs = projects.graph.load_yaml_all(fh.read())
                out += [o for d in docs for o in _objects(d)]
        except Exception:
            return [], name
    return out, None


def _kube_namespace(args: list[str]) -> str | None:
    """The namespace kubectl uses: the last -n or --namespace given (it reads them in order)."""
    ns, i = None, 0
    while i < len(args) and args[i] != "--":
        a = args[i]
        if a in ("-n", "--namespace") and i + 1 < len(args):
            ns, i = args[i + 1], i + 1
        elif a.startswith("--namespace="):
            ns = a.partition("=")[2]
        elif a.startswith("-n") and not a.startswith("--") and len(a) > 2:
            ns = a[2:].removeprefix("=")
        i += 1
    return ns


def _kubectl(args: list[str], cwd: str, shell: str, written=frozenset(),
             clis=frozenset()) -> tuple[str, str, str] | None:
    """(check, what, why) for a kubectl call that acts outside the brain namespace or on a node, else None. A write
    passes only in the brain namespace, naming no kind but the namespaced ones the guard knows, with each -f manifest
    read; a dry run and help pass. ``clis``: the node lifecycle CLIs (node_tools), a plugin among them read as one."""
    verb, pos, opts = _kube(args)
    if verb is None or verb in K_READS or (verb == "auth" and pos[:1] in (["can-i"], ["whoami"])) or \
            (verb == "rollout" and pos[:1] in (["status"], ["history"])) or verb in K_READ_PLUGINS or \
            any(o in opts for o in ("-h", "--help")) or \
            any(v != "none" for v in opts.get("--dry-run", [])):
        return None
    if f"kubectl-{verb.lower()}" in clis:
        return _node_cli(pos, f"kubectl {verb}")
    what = f"kubectl {verb}"
    if verb in K_NODE:
        return "cluster", what, "a node action"
    if verb not in K_WRITES:
        return "cluster", what, "a verb or plugin the guard does not read"
    if "--raw" in opts:
        return "cluster", what, "a raw API path"
    named = (pos[:1] if verb not in ("rollout", "set") else pos[1:2]) if verb in K_TYPED else []
    kinds = [t.split("/")[0] for x in named + [p for p in pos if "/" in p] for t in x.split(",") if t]
    why = next((r for k in kinds if (r := _kind_refusal(k))), None)
    if why:
        return "cluster", what, why
    if "-A" in opts or "--all-namespaces" in opts:
        return "cluster", what, "every namespace (-A)"
    if opts.get("-k") or opts.get("--kustomize"):
        return "cluster", what, ("a kustomization the guard does not read (build it to a file first: kubectl "
                                 "kustomize DIR > x.yaml)")
    ns = _kube_namespace(args)
    files = opts.get("-f", []) + opts.get("--filename", [])
    if files:
        objs, unread = _manifests(files, cwd, shell, "-R" in opts or "--recursive" in opts, written)
        if unread is not None:
            return "cluster", what, f"{unread} cannot be read (a local manifest can)"
        for o in objs:
            kind = str(o.get("kind") or "?")
            why = _kind_refusal(kind)
            if why:
                return "cluster", what, f"its {why}"
            md = o.get("metadata") if isinstance(o.get("metadata"), dict) else {}
            where = md.get("namespace") or ns
            if where != BRAIN_NAMESPACE:
                return "cluster", what, f"its {kind} goes to " + (f"namespace {where}" if where else
                                                                  "the context's namespace (no -n brain)")
        return None
    if ns != BRAIN_NAMESPACE:
        return "cluster", what, f"namespace {ns}" if ns else "the context's namespace (no -n brain)"
    return None


def _node_cli(args: list[str], prog: str) -> tuple[str, str, str] | None:
    """(check, what, why) for a verb of a node lifecycle CLI (power.node_clis) that does more than read, else None."""
    pos = _first(args, ("-o", "--output", "--context", "--kubeconfig", "-n", "--namespace", "--server", "--token"))
    verb = pos[0] if pos else ""
    if not verb or verb in NODE_CLI_READS or "--help" in args or "-h" in args:
        return None
    return "node", f"{prog} {verb}", "a node lifecycle verb of the platform's operator"


def _argocd(args: list[str]) -> tuple[str, str, str] | None:
    pos = _first(args, ARGO_VALUES)
    group, verb = (pos + ["", ""])[:2]
    if group in ("", "version", "context", "completion", "help", "login", "relogin", "logout", "account"):
        return None   # account, login and logout: the owner guard's (keys, accounts)
    if group == "app":
        if verb in ("", "get", "list", "diff", "history", "manifests", "resources", "logs", "wait", "man") or \
                (verb == "actions" and pos[2:3] == ["list"]):
            return None
        names = pos[2:]
        wide = _has(args, "-l", "--selector", "--all") or not names
        dest = next((args[i + 1] for i, a in enumerate(args[:-1]) if a == "--dest-namespace"),
                    next((a.partition("=")[2] for a in args if a.startswith("--dest-namespace=")), None))
        if verb == "create" and dest != BRAIN_NAMESPACE or (verb == "set" and dest not in (None, BRAIN_NAMESPACE)):
            return "cluster", f"argocd app {verb}", f"its destination namespace is {dest or 'not brain'}"
        if not wide and all(BRAIN_APP.match(n) for n in names):
            return None
        return "cluster", f"argocd app {verb}", "an application that is not the Brain's"
    if verb in ("", "list", "get"):
        return None
    return "cluster", f"argocd {group} {verb}", "ArgoCD's configuration"


def _py_target(args: list[str]) -> tuple[str, str]:
    """(the script, the module) python runs from its arguments (-X utf8 and -W ignore take a value)."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-m":
            return "", args[i + 1] if i + 1 < len(args) else ""
        if a in ("-X", "-W", "-Q"):
            i += 2
            continue
        if a == "-c" or not a.startswith("-"):
            return ("" if a == "-c" else a), ""
        i += 1
    return "", ""


ANSIBLE_POWER = {"reboot": "machine", "win_reboot": "machine", "shutdown": "machine", "wakeonlan": "wake",
                 "win_wakeonlan": "wake"}


def _power_command(words: list[str], cwd: str, shell: str, command: str, written=frozenset(),
                   tools=None) -> tuple[str, str, str] | None:
    """(check, what, why) when ``words`` acts on a machine's power or boot, wakes one, or writes to the cluster outside
    the brain namespace. ``tools``: the platform's node CLIs and services (node_tools), read from config.json when
    None."""
    tools = node_tools() if tools is None else tools
    clis = tools.get("node_clis", frozenset())
    name = re.split(r"[\\/]", words[0])[-1].lower()
    prog, args = _prog(words[0]), words[1:]
    low = [a.lower() for a in args]
    power = "a machine's power"
    if prog == "shutdown" and not set(low) & {"/a", "-a", "-c", "/?", "--help"}:
        return "machine", "shutdown", power
    if prog in ("poweroff", "reboot", "halt", "psshutdown", "rtcwake", "logoff", "pm-suspend", "pm-hibernate",
                "pm-suspend-hybrid", "stop-computer", "restart-computer") and "--help" not in low:
        return "machine", words[0], power
    if prog in ("init", "telinit") and set(args) & {"0", "6"}:
        return "machine", f"{prog} {'0' if '0' in args else '6'}", power
    if prog in ("systemctl", "loginctl"):
        verbs = [a for a in low if not a.startswith("-")]
        if verbs[:1] and verbs[0] in POWER_VERBS:
            return "machine", f"{prog} {verbs[0]}", power
        if verbs[:1] and verbs[0] in ("start", "isolate") and any(POWER_TARGETS.match(v) for v in verbs[1:]):
            return "machine", f"{prog} {verbs[0]} {verbs[1]}", power
        if prog == "systemctl" and verbs[:1] and verbs[0] in ("stop", "restart", "kill", "disable", "mask") and \
                {v.removesuffix(".service") for v in verbs[1:]} & (NODE_SERVICES | tools.get("node_services", set())):
            return "node", f"systemctl {verbs[0]} {verbs[1]}", "a cluster node's service"
    if prog == "pmset" and set(low) & {"sleepnow", "schedule", "repeat", "restart", "shutdown"}:
        return "machine", "pmset", power
    if prog == "osascript" and re.search(r"(?i)\b(?:shut down|restart|sleep)\b", _text(args)):
        return "machine", "osascript", power
    if prog in ("dbus-send", "busctl", "gdbus") and "login1" in _text(args) and \
            re.search(r"\b(?:PowerOff|Reboot|Suspend|Hibernate|HybridSleep|Halt)\b", _text(args)):
        return "machine", f"{prog} (logind)", power
    if prog == "rundll32" and re.search(r"(?i)powrprof|SetSuspendState|ExitWindowsEx|LockWorkStation", _text(args)):
        return "machine", "rundll32 (power)", power
    if prog == "nircmd" and low[:1] and low[0] in ("standby", "hibernate", "exitwin", "initshutdown"):
        return "machine", f"nircmd {low[0]}", power
    if prog == "wmic" and "call" in low and set(low) & {"shutdown", "reboot", "win32shutdown"}:
        return "machine", "wmic os call", power
    if WIN_POWER.search(words[0]) or (prog in ("invoke-cimmethod", "invoke-wmimethod") and
                                      re.search(r"(?i)\b(?:Shutdown|Reboot|Win32Shutdown)\b", _text(args))):
        return "machine", words[0], power
    if shell == "ps" and re.match(r"(?i)^\.(?:reboot|shutdown)$", words[0]) and \
            re.search(r"(?i)win32_operatingsystem", command):   # (gwmi Win32_OperatingSystem).Reboot()
        return "machine", f"Win32_OperatingSystem{words[0]}()", power
    if prog == "ansible":
        mod = next((args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-m", "--module-name")), "")
        check = ANSIBLE_POWER.get(mod.rsplit(".", 1)[-1])
        if check:
            return check, f"ansible -m {mod}", power if check == "machine" else "Wake-on-LAN"
    if prog == "bcdedit" and low and "/enum" not in low and not set(low) <= {"/v", "/?"}:
        return "machine", "bcdedit (the next boot)", "a machine's boot configuration (arming PXE)"
    if prog == "efibootmgr" and not set(low) <= {"-v", "--verbose"}:
        return "machine", "efibootmgr (the next boot)", "a machine's boot configuration (arming PXE)"
    if prog == "ipmitool":
        if ("power" in low and set(low) & {"on", "off", "cycle", "reset", "soft", "diag", "up", "down"}) or \
                "bootdev" in low or "bootparam" in low or ("mc" in low and "reset" in low):
            return "machine", "ipmitool (power or boot)", power
    if prog == "racadm" and "serveraction" in low:
        return "machine", "racadm serveraction", power
    if name in NODE_SCRIPTS:
        return "node", name, "a cluster node"
    if prog in WAKE:
        return "wake", prog, "Wake-on-LAN"
    if prog in clis:
        return _node_cli(args, prog)
    interpreter = re.fullmatch(r"python[\d.]*w?|py", prog)
    if interpreter or NODE_POWER.search(name):
        target, module = (name, "") if not interpreter else _py_target(args)
        if module == "wakeonlan":
            return "wake", "python -m wakeonlan", "Wake-on-LAN"
        if (NODE_POWER.search(target) or NODE_POWER.search(module)) and \
                not set(low) & {"status", "--dry-run", "--help", "-h"}:
            return "node", f"{target or module} (Σ-NODE-POWER-CORE)", "a cluster node's power"
    lang = "python" if interpreter else prog
    if lang in INLINE:
        code = _inline(args, *INLINE[lang][:2])
        if code and MAGIC.search(code[0]):
            return "wake", f"{prog} (a magic packet)", "Wake-on-LAN"
        if code and BOT.search(code[0]) and re.search(r"(?i)https?://|requests|urllib|telegram", code[0]):
            return "bot", f"{prog} /power", "the /power bot"
    if shell == "ps" and MAGIC.search(_text(words)):
        return "wake", "a magic packet", "Wake-on-LAN"
    if prog in KUBECTL or (prog in ("k3s", "microk8s") and args[:1] == ["kubectl"]) or name == "microk8s.kubectl":
        return _kubectl(args[1:] if prog in ("k3s", "microk8s") else args, cwd, shell, written, clis)
    if prog == "helm":
        verb = next((a for a in args if a in H_VERBS), "")
        if verb in H_WRITES and not set(args) & {"--help", "-h", "--dry-run"}:
            return "cluster", f"helm {verb}", "what a chart writes is not read (render it: helm template ... > " \
                                              "x.yaml, then kubectl apply -f x.yaml -n brain)"
    if prog == "argocd":
        return _argocd(args)
    if prog in BOT_SENDERS and BOT.search(command if shell == "ps" else _text(args)):
        return "bot", f"{prog} /power", "the /power bot"
    return None


def check_power(cmds, powershell: bool = False, command: str = ""):
    """(check, reason, request) for a call that acts on a machine's power or boot, wakes one, uses the /power bot or
    writes to the cluster outside the brain namespace, locally or over ssh; else None."""
    shell = "powershell" if powershell else "bash"
    written, tools = None, node_tools()
    for words, d, sh, top in actions(cmds, "ps" if powershell else "bash", command=command):
        if "--help" in words[1:] or "/?" in words[1:]:
            continue
        if written is None and _prog(words[0]) in KUBECTL | {"k3s", "microk8s"}:
            written = frozenset(os.path.normcase(os.path.abspath(str(t)))
                                for _, t in shell_writes(cmds, "ps" if powershell else "bash"))
        hit = _power_command(words, d, sh, command, written or frozenset(), tools)
        if not hit:
            continue
        check, what, why = hit
        remote, owner = " over ssh" if sh == "ssh" else "", config.owner_of()
        if check == "cluster":
            reason = (f"{what}{remote} refused: {why}; the Brain writes to the cluster only in the {BRAIN_NAMESPACE} "
                      f"namespace (kubectl -n {BRAIN_NAMESPACE} on local manifests), else through the GitOps PR (its "
                      f"manifests in its repo, applied by ArgoCD) or {owner}'s queue")
        else:
            reason = (f"{what}{remote} refused: {why} is {owner}'s to act on (TOPO-2: the Brain observes and asks, "
                      f"never acts); the gated path is {owner}'s queue, later an energy intent for the platform's "
                      "operator after their go")
        return check, reason, _request(check, what + remote, top, shell)
    return None


# --- a search over the whole machine (wi-brain-orphan-process-watch) ------------------------------------------------
# A file search or a recursive grep from / or a drive's root reads every disk, can run for hours and outlive the
# session that started it (an orphan that slowed the guard past its deadline on five pushes): the search guard refuses
# it and names a bounded path. A depth bound of SEARCH_DEPTH or less lets it through (find / -maxdepth 2).

SEARCH_DEPTH = 3
FIND_PROGS = {"find", "bfs", "gfind"}
GREP_PROGS = {"grep", "egrep", "fgrep", "ggrep", "rgrep"}
RG_PROGS = {"rg", "ag", "ack", "ack-grep"}
FD_PROGS = {"fd", "fdfind"}
GCI_PROGS = {"get-childitem", "gci", "childitem", "dir", "ls"}   # PowerShell's names (and bash's ls -R, tree)
GREP_LONGS = ("regexp", "file", "max-count", "after-context", "before-context", "context", "directories", "devices",
              "include", "exclude", "exclude-dir", "exclude-from", "label", "color", "colour", "binary-files")
RG_LONGS = ("regexp", "file", "glob", "iglob", "type", "type-not", "type-add", "type-clear", "max-count",
            "after-context", "before-context", "context", "threads", "max-columns", "max-depth", "replace", "sort",
            "sortr", "max-filesize", "path-separator", "encoding", "engine", "pre", "pre-glob", "ignore-file",
            "color", "colors", "context-separator", "field-match-separator", "dfa-size-limit", "regex-size-limit",
            "depth", "ignore-dir", "match")
FD_LONGS = ("extension", "type", "exclude", "max-depth", "min-depth", "exact-depth", "exec", "exec-batch", "size",
            "color", "threads", "changed-within", "changed-before", "owner", "max-results", "ignore-file",
            "path-separator", "base-directory", "search-path", "format", "max-buffer-time", "batch-size", "and")
DRIVE_ROOT = lazyre.compile(r"^(?:[A-Za-z]:[\\/]*|/(?:mnt/|cygdrive/)?[A-Za-z]/*|[\\/]+\.?)$")


def _depth_ok(value: str) -> bool:
    return value.isdigit() and int(value) <= SEARCH_DEPTH


def _root(arg: str, cwd: str) -> bool:
    """Whether ``arg``, from ``cwd``, names the root of the machine or of a drive (/, /*, C:\\, Git Bash's /c, WSL's
    /mnt/c); a word that only a variable or a substitution could tell is read from ``cwd`` (brain.guards._path)."""
    word = arg.strip().strip("\"'")
    word = re.sub(r"(?<=[\\/])\*$", "", word) or word   # /* : the shell expands it to every top folder
    # a "." path part names the same folder (C:\.\, /mnt/c/./): read alike on every system, a drive's path is no
    # relative one where the drive is not (C: on Linux); never after a colon (C:. is the drive's current folder)
    if DRIVE_ROOT.match(re.sub(r"(?<=[\\/])\.(?=[\\/]|$)", "", word) or word):
        return True
    p = _path(word, cwd)
    return os.path.dirname(p) == p


def _find_paths(args: list[str]) -> tuple[list[str], bool]:
    i = 0
    while i < len(args) and (args[i] in ("-H", "-L", "-P", "-D") or args[i].startswith("-O")):
        i += 2 if args[i] == "-D" else 1
    paths = []
    while i < len(args) and not args[i].startswith(("-", "(", "!", ",", "\\(")):
        paths.append(args[i])
        i += 1
    rest = args[i:]
    bounded = any(a == "-maxdepth" and k + 1 < len(rest) and _depth_ok(rest[k + 1]) for k, a in enumerate(rest))
    return paths or ["."], bounded


def _pattern_paths(pos: list[str], opts: list[tuple[str, str]], given=("-e", "-f", "--regexp", "--file")) -> list[str]:
    """A grep's folders: its positionals past the pattern, unless an option gives the pattern; none: the folder."""
    return (pos if any(o in given for o, _ in opts) else pos[1:]) or ["."]


def _grep_paths(args: list[str], always: bool = False) -> tuple[list[str], bool] | None:
    pos, opts = _getopt(args, "efmABCdD", GREP_LONGS)
    recursive = always or any(o in ("-r", "-R", "--recursive", "--dereference-recursive") or
                              (o in ("-d", "--directories") and v == "recurse") for o, v in opts)
    return (_pattern_paths(pos, opts), False) if recursive else None


RG_GIVEN = ("-e", "-f", "--regexp", "--file", "--files")   # rg's options that give the pattern (or need none)


def _rg_paths(args: list[str], values: str = "efgtTmABCjMEdrG", given=RG_GIVEN) -> tuple[list[str], bool]:
    """rg's folders; ag and ack read the same way with their own options that take a value (their -r is recursion,
    no value) and give the pattern: their -g takes the file pattern, the search's own, where rg's -g is a glob that
    filters the files (rg -g '*.py' foo /: foo is the pattern, / the folder)."""
    pos, opts = _getopt(args, values, RG_LONGS)
    bounded = any(o in ("--max-depth", "--depth", "-d") and _depth_ok(v) for o, v in opts)
    return _pattern_paths(pos, opts, given), bounded


AG_VALUES = "ABCGgmp"     # ag's short options that take a value
ACK_VALUES = "ABCgm"      # ack's


def _fd_paths(args: list[str]) -> tuple[list[str], bool]:
    pos, opts = _getopt(args, "etEdxXScjo", FD_LONGS)
    paths = pos[1:] + [v for o, v in opts if o in ("--search-path", "--base-directory")]
    return paths or ["."], any(o in ("--max-depth", "--exact-depth", "-d") and _depth_ok(v) for o, v in opts)


def _tree_paths(args: list[str]) -> tuple[list[str], bool]:
    pos, opts = _getopt(args, "LPIo", ("filelimit", "timefmt", "charset", "sort", "prune", "level"))
    return pos or ["."], any(o in ("-L", "--level") and _depth_ok(v) for o, v in opts)


def _ls_paths(args: list[str]) -> tuple[list[str], bool] | None:
    pos, opts = _getopt(args, "IwT", ("ignore", "width", "tabsize", "format", "sort", "time", "color", "block-size"))
    return (pos or ["."], False) if any(o in ("-R", "--recursive") for o, _ in opts) else None


GCI_VALUES = ("path", "literalpath", "lp", "filter", "include", "exclude", "depth", "attributes", "erroraction",
              "ea", "errorvariable", "ev", "warningaction", "wa", "warningvariable", "wv", "informationaction",
              "infa", "informationvariable", "iv", "outvariable", "ov", "outbuffer", "ob", "pipelinevariable", "pv",
              "stream", "codesigningcert")


SWITCH_OFF = ("$false", "0", "$null")   # a PowerShell switch given one of these values is off: -Recurse:$false


def _recurse(word: str) -> bool:
    """-Recurse or one of its abbreviations (-r, -re, -rec...), bare or given a value that is not off (-Recurse:$true,
    -Recurse:$x: a value only the shell could tell reads as on)."""
    name, colon, value = word.lower().partition(":")
    if not (len(name) >= 2 and name.startswith("-") and "-recurse".startswith(name)):
        return False
    return not colon or value.strip("\"'") not in SWITCH_OFF


def _gci_param(word: str) -> tuple[str | None, str | None]:
    """(the Get-ChildItem parameter that takes a value ``word`` names, the value it holds itself: -Path:C:\\); (None,
    None) for a switch (-Recurse, -Force) or a positional."""
    if not word.startswith("-") or _recurse(word):
        return None, None
    name, colon, value = word[1:].partition(":")
    param = next((p for p in GCI_VALUES if p.startswith(name.lower())), None) if name else None
    return param, (value if colon and value else None)


def _gci_paths(args: list[str]) -> tuple[list[str], bool] | None:
    if not any(_recurse(a) for a in args):
        return None
    paths, i, bounded = [], 0, False
    while i < len(args):
        param, value = _gci_param(args[i])
        step = 1
        if param and value is None and i + 1 < len(args):
            value, step = args[i + 1], 2
        if param and value is not None:
            if param in ("path", "literalpath", "lp"):
                paths.append(value)
            bounded = bounded or (param == "depth" and _depth_ok(value))
        elif not args[i].startswith("-"):
            paths.append(args[i])
        i += step
    return paths or ["."], bounded


def _tree_com_paths(args: list[str]) -> tuple[list[str], bool]:
    """Windows' tree.com (tree C:\\ /f): its folder, its /f and /a switches set aside."""
    return [a for a in args if not re.fullmatch(r"/[A-Za-z]", a)] or ["."], False


def _where_paths(args: list[str]) -> tuple[list[str], bool] | None:
    """cmd's where /r DIR NAME."""
    return ([args[1]], False) if len(args) > 1 and args[0].lower() == "/r" else None


# (program, shell) -> its reader; shell "*" for both. ls, dir and tree are other programs in each shell, and
# PowerShell's find is Windows' find.exe (find /v /c "" f searches a file's text, no folder).
SEARCH_READERS = {**{(p, "bash"): _find_paths for p in FIND_PROGS}, **{(p, "*"): _grep_paths for p in GREP_PROGS},
                  ("rgrep", "*"): lambda a: _grep_paths(a, always=True),
                  ("rg", "*"): _rg_paths, ("ag", "*"): lambda a: _rg_paths(a, AG_VALUES, (*RG_GIVEN, "-g")),
                  **{(p, "*"): lambda a: _rg_paths(a, ACK_VALUES, (*RG_GIVEN, "-g")) for p in ("ack", "ack-grep")},
                  **{(p, "*"): _fd_paths for p in FD_PROGS},
                  ("tree", "bash"): _tree_paths, ("tree", "ps"): _tree_com_paths, ("ls", "bash"): _ls_paths,
                  **{(p, "ps"): _gci_paths for p in GCI_PROGS}, ("where", "*"): _where_paths}


def _search_paths(prog: str, args: list[str], shell: str) -> tuple[list[str], bool] | None:
    """(the folders a search program reads, whether a depth bound of SEARCH_DEPTH or less holds it) for a call that
    searches recursively; None for any other call (a grep that is not recursive, a listing that is not -R)."""
    read = SEARCH_READERS.get((prog, shell)) or SEARCH_READERS.get((prog, "*"))
    return read(args) if read else None


def check_search(cmds, powershell: bool = False, command: str = "") -> str | None:
    """The refusal of a file search or a recursive grep from the root of the machine or of a drive (find, bfs, fd,
    grep -r, rg, ag, ack, ls -R, tree, Get-ChildItem -Recurse, cmd's where /r; inside bash -c, ssh and the like too),
    naming a bounded path; None for any other call. A depth bound of SEARCH_DEPTH or less lets it through."""
    for words, d, sh, _ in actions(cmds, "ps" if powershell else "bash", command=command):
        if "--help" in words[1:]:
            continue
        prog = _prog(words[0])
        found = _search_paths(prog, words[1:], "ps" if sh == "ps" else "bash")
        if not found:
            continue
        paths, bounded = found
        roots = [p for p in paths if _root(p, d)]
        if not roots or bounded:
            continue
        here = d if not _root(d, d) else os.path.expanduser("~")
        word = roots[0].strip("\"'")
        root = word if DRIVE_ROOT.match(word) or word.startswith(("/", "\\")) else f"{word} in {d}"
        return (f"{prog} from {root} refused: a search over the whole machine reads every disk, can run for hours and "
                f"outlive the session that started it; search a bounded path instead, such as {here} or a folder "
                f"under it, or bound its depth (find -maxdepth {SEARCH_DEPTH}, rg --max-depth {SEARCH_DEPTH})")
    return None


# --- third-party kits (wi-brain-guard-third-party, EXT-6) ----------------------------------------------------------

DOWNLOADERS = {"curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod", "http", "https", "xh"}
WEBCLIENT = lazyre.compile(r"(?i)^\.?Download(?:String|Data)$|^\(?(?:system\.)?net\.webclient\)?$")
SCRIPT_READERS = lazyre.compile(r"^(?:python[\d.]*|py|node|perl|ruby)$")   # run the script stdin holds when none is named
# A text a shell runs (sh -c, eval, a here-string) that is a download's output: "$(curl ...)", `wget -qO- ...`.
EVALUATED = lazyre.compile(r"(?i)^\s*(?:\$\(|`)\s*(?:[\w.~:-]*[\\/])?(?:curl|wget|https?|xh)(?:\.exe)?(?=[\s)`]|$)")
EVALUATORS = lazyre.compile(r"(?i)^(?:iex|invoke-expression|\[scriptblock\]::create)$")   # PowerShell runs its text
# SCRIPT_READERS' short options: (those that give code of its own, those that take a value).
SCRIPT_OPTS = {"python": ("cm", "WX"), "node": ("ep", "r"), "perl": ("eE", "IMm"), "ruby": ("e", "IrC")}
# claude plugin install's options that take a value (the CLI 2.1.x), and marketplace add's list (--sparse a b).
PLUGIN_VALUES = ("-s", "--scope", "--config", "--marketplace", "--accept-command", "--registry")
PLUGIN_LISTS = ("--sparse",)
KIT_HELP = ("--help", "-h")
SKILLS_READS = ("--list", "-l")   # skills add REPO --list lists a repo's skills, installs none


def _downloads(prog: str, words: list[str]) -> bool:
    """Whether the simple command ``words`` fetches from the network what it prints (curl, wget, iwr, a WebClient)."""
    return prog in DOWNLOADERS or any(WEBCLIENT.match(w) for w in words)


def _reads_script(prog: str, args: list[str], shell: str) -> bool:
    """Whether ``prog`` runs as a script what stdin holds: a shell reading stdin (_reads_stdin), iex with no command
    of its own, or python, node, perl and ruby with no script named (or -, /dev/stdin) and no -c, -m or -e."""
    if _reads_stdin(prog, args, shell):
        return True
    return bool(SCRIPT_READERS.match(prog)) and _script_kind(prog, args) == "stdin"


def _script_kind(prog: str, args: list[str]) -> str:
    """What python, node, perl or ruby (``prog``) runs from ``args``: "stdin" (no script named, or -, /dev/stdin),
    "file" (a script named) or "code" (its own: -c, -m, -e, --eval). Each one's own options that take a value
    (SCRIPT_OPTS) skip it: python -I takes none, ruby -I does."""
    code, values = SCRIPT_OPTS["python" if prog.startswith("py") else prog]
    i = 0
    while i < len(args):
        a = args[i]
        if a in STDIN_PATHS:
            return "stdin"
        if a in ("--eval", "--print"):
            return "code"
        if a in ("--require", "--import"):
            i += 2
            continue
        if not a.startswith("-"):
            return "file"
        for k, ch in enumerate(a[1:] if not a.startswith("--") else "", 1):
            if ch in code:
                return "code"
            if ch in values:   # a value option ends its cluster; at its end, the value is the next word
                i += k == len(a) - 1
                break
        i += 1
    return "stdin"


def _runs_substitution(prog: str, args: list[str]) -> bool:
    """Whether a <( ) after ``args`` is what ``prog`` runs: source's or .'s first operand, a shell's or an
    interpreter's when it names no script before it (code of its own, sh -c, may read it: counted); a script named
    first reads the download as data (python3 analyze.py <(curl ...))."""
    if prog in ("source", "."):
        return not [a for a in args if not a.startswith("-")]
    if SHELLS.get(prog) == "bash":
        opts, pos = _bash_words(args)   # the same reading as _bash_reads_stdin's
        return not pos or _bash_short(opts, "c")
    return bool(SCRIPT_READERS.match(prog)) and _script_kind(prog, args) != "file"


def plugin_sources() -> tuple[set[str], set[str]]:
    """(the marketplace names, the sources) the owner allows a session to install or add from: config.json's
    ``adapters.claude.sources`` (an entry with a / or \\ is a source: owner/repo, a git URL, a folder; else a
    marketplace name), plus the brain's own marketplace, its source repo and its folder."""
    cfg = config.load()
    own = config.claude(cfg)
    adapters = cfg.data.get("adapters") if isinstance(cfg.data.get("adapters"), dict) else {}
    given = (adapters.get("claude") or {}).get("sources") if isinstance(adapters.get("claude"), dict) else None
    entries = [e for e in given if isinstance(e, str) and e] if isinstance(given, list) else []
    names = {own["marketplace"].lower()} | {e.lower() for e in entries if not re.search(r"[\\/]", e)}
    sources = {_source(e, str(cfg.root)) for e in entries if re.search(r"[\\/]", e)}
    sources |= {_source(own["source"], str(cfg.root))} if own["source"] else set()
    sources.add(_source(str(cfg.root), str(cfg.root)))
    return names, sources


def _source(text: str, cwd: str) -> str:
    """A plugin source as one comparable string: owner/repo for GitHub (its URL, git@github.com:, or owner/repo; a
    #ref or @ref dropped), the URL for another git host, else the folder it names, from ``cwd``."""
    t = text.strip().rstrip("/")
    m = re.match(r"(?i)^(?:https?://(?:www\.)?github\.com/|git@github\.com:|ssh://git@github\.com/)?"
                 r"([\w-][\w.-]*)/([\w.-]+?)(?:\.git)?(?:[#@][\w./-]*)?$", t)
    if m and (re.match(r"(?i)^(?:https?|git@|ssh:)", t) or not os.path.isdir(_path(t, cwd))):
        return f"{m[1]}/{m[2]}".lower()
    if re.match(r"(?i)^(?:https?|ssh|git)://|^[\w.-]+@[\w.-]+:", t):
        return t.lower()
    return os.path.normcase(os.path.normpath(_path(t, cwd)))


def _kit_command(prog: str, args: list[str], d: str) -> tuple[str, str] | None:
    """(check, what) when the simple command adds a plugin, a marketplace or a skill from outside the owner's list:
    claude plugin install NAME@MARKETPLACE (and its --marketplace SOURCE), claude plugin marketplace add SOURCE, skills
    add (npx, bunx, bun x, pnpm dlx); its --list only lists. claude's global options may come before plugin. npm's
    Windows shims (claude.cmd, claude.ps1, skills.cmd, npx.cmd) are the programs they start (_prog)."""
    if re.sub(r"(?<=.)@[^/]*$", "", prog) == "skills" and _first(args)[:1] == ["add"]:
        if any(a in SKILLS_READS for a in args):
            return None
        return "skills", f"skills add {' '.join(_first(args)[1:2])}".rstrip()
    if prog != "claude":
        return None
    at = next((k for k, a in enumerate(args) if a in ("plugin", "plugins")), None)
    return None if at is None else _plugin_command(args[at + 1:], d)


def _drop_lists(args: list[str]) -> list[str]:
    """``args`` without PLUGIN_LISTS' options and their values (the words up to the next option, or past a --)."""
    out, listing = [], False
    for a in args:
        if a in PLUGIN_LISTS:
            listing = True
        elif listing and not a.startswith("-"):
            continue
        else:
            listing = False
            out.append(a)
    return out


def _plugin_command(args: list[str], d: str) -> tuple[str, str] | None:
    """(check, what) for claude plugin's ``args`` (after the plugin word): every operand of install is a plugin it
    checks, and every operand of marketplace add a source, so an option's value never shifts what is checked."""
    pos = _first(_drop_lists(args), PLUGIN_VALUES)
    names, sources = plugin_sources() if pos[:1] in (["install"], ["i"]) or pos[:2] == ["marketplace", "add"] \
        else (set(), set())
    if pos[:1] in (["install"], ["i"]):
        for spec in pos[1:]:
            market = spec.rpartition("@")[2].lower() if "@" in spec else ""
            if market not in names:
                return "plugin", f"claude plugin install {spec} (" + (f"marketplace {market}" if market else
                                                                       "no marketplace named") + ")"
        for source in _option_values(args, ("--marketplace",)):
            if _source(source, d) not in sources:
                return "plugin", f"claude plugin install --marketplace {source}"
    elif pos[:2] == ["marketplace", "add"]:
        for source in pos[2:]:
            if _source(source, d) not in sources:
                return "plugin", f"claude plugin marketplace add {source}"
    return None


def check_third_party(cmds, cwd: str, powershell: bool = False, command: str = ""):
    """(check, reason, request) when the call installs or runs a third-party kit: a downloaded script fed to a shell
    or an interpreter (curl | sh, sh -c "$(curl ...)", bash <(curl ...), iwr | iex, iex (iwr ...)), a plugin or a
    marketplace from outside the owner's list (plugin_sources), or skills add; seen through what actions() sees
    (wrappers, launchers, nested shells, ssh, what a command feeds a shell). The request of a download is the call's
    whole text, of the others the outermost command that holds it."""
    sub = "ps" if powershell else "bash"
    shell = "powershell" if powershell else "bash"
    owner = config.owner_of()

    def refusal(check, what, top):
        why = {"download": "a downloaded script would run unread",
               "plugin": f"its source is not in {owner}'s list, config.json adapters.claude.sources",
               "skills": "a third-party skill would install unread"}[check]
        return (check, f"{what} refused: a session never installs or runs a third-party kit ({why}); {owner} reads "
                       "it first and runs it themself", _request(check, what, top, shell, cwd))
    for words, d, _, top in actions(cmds, sub, command=command):
        hit = None if any(a in KIT_HELP for a in words[1:]) else _kit_command(_prog(words[0]), words[1:], d)
        if hit:
            return refusal(*hit, top)
    what = _fed_download(command, sub)
    return refusal("download", what, command) if what else None


def _plain(raw: list[str], shell: str) -> tuple[list[str], bool]:
    """(the words of the program a segment runs, whether it reads stdin from a file): its redirections and leading
    assignments dropped, past wrappers (sudo, env) and launchers (uv run, npx, Start-Process)."""
    marks = {i for i, w in enumerate(raw) if w.startswith(REDIRECT)}
    own = any(raw[i].endswith("<") for i in marks)
    words = [w for i, w in enumerate(raw) if i not in marks and i - 1 not in marks]
    while words and ASSIGN.match(words[0]):
        words = words[1:]
    words = _unwrap(words)
    for _ in range(3):
        run = words and (_launched(_prog(words[0]), words[1:], shell) or _launcher(_prog(words[0]), words[1:]))
        if not run:
            break
        words = _unwrap(run)
    return words, own


def _ps_subexpression_download(args: list[str]) -> str:
    """The download in a $( ) of iex's string, which PowerShell expands before iex runs it: iex "& { $(irm URL) }"
    (Microsoft's own installer line) and iex "$(irm URL)"; '' when none."""
    for arg in args:
        i = arg.find("$(")
        while i >= 0:
            j = _subst_end(arg, i)
            for seg in segments(arg[i + 2:j if j > 0 else len(arg)], True):
                words = _plain(seg, "ps")[0]
                if words and _downloads(_prog(words[0]), words):
                    return _prog(words[0]) if _prog(words[0]) in DOWNLOADERS else "a WebClient download"
            i = arg.find("$(", i + 2)
    return ""


def _substituted_download(segs: list[list[str]], k: int, shell: str) -> str | None:
    """The download a process substitution opened at segment ``k`` (the <( of segs[k - 1]) feeds the program that
    runs it as a script (_runs_substitution: bash <(curl ...), source <(curl ...)), else None."""
    runner = _plain(segs[k - 1], shell)[0]
    prog = _prog(runner[0]) if runner else ""
    if not (SHELLS.get(prog) == "bash" or prog in ("source", ".") or SCRIPT_READERS.match(prog)) or \
            not _runs_substitution(prog, runner[1:]):
        return None
    depth_in, j = 1, k + 1
    while j < len(segs) and depth_in:
        depth_in += {SUBSHELL[0]: 1, SUBSHELL[1]: -1}.get(segs[j][0], 0)
        inner = _plain(segs[j], shell)[0]
        if depth_in and inner and _downloads(_prog(inner[0]), inner):
            return f"{_prog(inner[0])} run by {prog} through <( )"
        j += 1
    return None


def _fed_download(text: str, shell: str = "bash", depth: int = 0) -> str | None:
    """What runs a download as a script in the command ``text`` read by ``shell`` (bash, ps, or ssh: a remote bash),
    else None: a download piped, through any filter, to a shell or an interpreter reading stdin (curl | sh, wget -qO- |
    python3 -, iwr | iex); a download in a process substitution a shell or source runs (bash <(curl ...)); a
    PowerShell statement where iex meets a download (iex (iwr ...)); the text of sh -c, eval or a here-string that is a
    download's output (sh -c "$(curl ...)"); and the same in what the call runs in turn (nested shells, launchers,
    ssh's remote command, a heredoc fed to a shell). A download to a file, then a script run (curl -o f; python - <<EOF)
    is no pipe: it passes."""
    if depth > 4 or not text:
        return None
    links: dict[int, str] = {}
    segs = segments(text, shell == "ps", links)
    piped = stated = ""   # the download whose output flows down this pipe, the one of this PowerShell statement
    evaluator = readers = False
    for k, raw in enumerate(segs):
        if links.get(k) == ";":
            piped = stated = ""
            evaluator = False
        if raw[0] in SUBSHELL:
            if links.get(k) == "<(" and k and segs[k - 1][0] not in SUBSHELL and \
                    (found := _substituted_download(segs, k, shell)):
                return found
            continue
        words, own = _plain(raw, shell)
        if not words:
            continue
        prog, args = _prog(words[0]), words[1:]
        if _downloads(prog, words):
            piped = piped or (prog if prog in DOWNLOADERS else "a WebClient download")
            stated = stated or piped
        if shell == "ps" and EVALUATORS.match(words[0]):
            evaluator = True
            if inner := _ps_subexpression_download(args):
                return f"{inner} fed to iex"
        if evaluator and stated:
            return f"{stated} fed to iex"
        if "<<<" in args[:-1]:   # bash <<< "$(curl ...)": the here-string is stdin
            here = args[args.index("<<<") + 1]
            args = [a for i, a in enumerate(args) if a != "<<<" and args[i - 1:i] != ["<<<"]]
            if EVALUATED.search(here) and _reads_script(prog, args, shell):
                return f"{prog} running a download's output"
            own = True
        if piped and not own and _reads_script(prog, args, shell):
            return f"{piped} piped to {prog}"
        nested = _nested(prog, args, ".", "bash" if shell == "ssh" else shell)
        if nested and nested[0]:
            if nested[1] == "bash" and EVALUATED.search(nested[0]):
                return f"{prog} running a download's output"
            found = _fed_download(nested[0], "bash" if nested[1] == "bash" else "ps", depth + 1)
        elif text_run := _launched_text(prog, args):
            if text_run[1] != "ps" and EVALUATED.search(text_run[0]):
                return f"{prog} running a download's output"
            found = _fed_download(text_run[0], text_run[1], depth + 1)
        elif prog in ("ssh", "plink") and (remote := _ssh_remote(args)):
            found = _fed_download(" ".join(remote), "ssh", depth + 1)
        else:
            found = None
        if found:
            return found
        readers = readers or bool(_reads_stdin(prog, args, shell))
    if readers:
        for body in _heredocs(text):
            found = _fed_download(body, shell, depth + 1)
            if found:
                return found
    return None


# --- AI attribution ----------------------------------------------------------------------------------------------

def _read_file(name: str, cwd: str) -> str:
    """The text of a regular file of at most MAX_FILE characters, '' for any other: a FIFO or a device has no size, and
    reading one would block or never end, then the guards' deadline would let the call through."""
    if not name or name == "-":
        return ""
    p = _path(name, cwd)
    try:
        if stat.S_ISREG(os.stat(p).st_mode):
            with open(p, encoding="utf-8", errors="replace") as fh:
                text = fh.read(MAX_FILE + 1)
            return text if len(text) <= MAX_FILE else ""
    except OSError:
        pass
    return ""


def check_attribution(command: str, cmds: list[tuple[list[str], str]]) -> str | None:
    texts, what = [], ""
    for words, d in cmds:
        prog = _prog(words[0])
        if prog == "git":
            parts = git_parts(words, d)
            if not parts or parts[1] != "commit":
                continue
            what, args, files = "git commit message", parts[2], ("-F", "--file")
            d = parts[0]
        elif prog == "gh" and len(words) > 2 and words[1] == "pr" and words[2] in ("create", "edit"):
            what, args, files = f"gh pr {words[2]} text", words[3:], ("-F", "--body-file")
        else:
            continue
        texts += [a.partition("=")[2] if a.startswith("--") else a for a in args]
        texts += [_read_file(f, d) for f in _option_values(args, files)]
    if not what:
        return None
    for text in (command, *texts):
        if any(rx.search(text) for rx in ATTRIBUTION):
            return (f"{what} refused: it holds an AI attribution line (Co-Authored-By: Claude, Generated with Claude "
                    f"Code); {config.owner_of()}'s repos take none, remove the line")
    return None


# --- secrets in what a commit records ----------------------------------------------------------------------------

def _run(args: list[str], cwd: str, timeout: float = 10, env: dict[str, str] | None = None) \
        -> subprocess.CompletedProcess:
    asked, key = None, None
    if args[:2] == ["git", "rev-parse"] and env is None:
        # one answer per call judged (a commit asked git the same 5 times); another environment asks for itself
        asked, key = getattr(_local, "asked", None), (tuple(args), cwd)
        if asked is not None and key in asked:
            return asked[key]
    if args and args[0] == "git":   # by its path, never one in the hook's working directory (round 8 #8)
        args = [floor.git(), *args[1:]]
    out = subprocess.run(args, cwd=cwd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL, env=env)
    if asked is not None:
        asked[key] = out
    return out


def _secret_names(line: str, path: str = "") -> list[str]:
    return secretscan.find_in_line(line, path)


def scan_diff(diff: str, merged: Merged | None = None) -> list[str]:
    """``file:line (pattern)`` for every added line of a unified diff that looks like a secret (brain.diffs reads
    it; a line under a strict folder is judged by its path, brain.secretscan.STRICT), less those ``merged`` holds."""
    out: list[str] = []
    for path, rows in diffs.added_lines(diff).items():
        added = dict(rows) if merged else {}
        out += [f"{path}:{n} ({names[0]})" for n, text in rows if (names := _secret_names(text, path))
                and not (merged and merged.holds(path, added, n, n))]
    return out


def scan_text(path: str, text: str) -> list[str]:
    return [f"{path}:{i} ({names[0]})" for i, line in enumerate(text.splitlines(), 1)
            if (names := _secret_names(line, path))]


DIGEST_RULES = {"assignment", "generic-api-key"}   # the two rules that read a word, then a value: ours, gitleaks' own
DIGESTS_READ = 50   # the most findings of a commit checked against the files they name; the others stay refused
_DIGEST_LINE = lazyre.compile(r'\s*"([^"\\]{1,400})"\s*:\s*"(?:sha256[-:])?([0-9a-f]{64})",?\s*')
_HIT = lazyre.compile(r"(?s)(.+):(\d+) \((.+)\)")


def _blob(repo: str, name: str, top: str, staged: bool) -> bytes | None:
    """The bytes of ``name`` (from the top) as the commit records them: the index's when ``staged``, else those of the
    regular file a git add would stage (never an ignored one, a link or a big one). None for any other."""
    try:
        if staged:
            r = _run(["git", "cat-file", "blob", f":{name}"], repo)
            return r.stdout if r.returncode == 0 else None
        r = _run(["git", "--literal-pathspecs", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--",
                  name], top)
        if r.returncode or os.fsencode(name) not in r.stdout.split(b"\0"):
            return None
        p = os.path.join(top, name)
        info = os.lstat(p)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
            return None
        with open(p, "rb") as fh:
            return fh.read()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def is_file_digest(repo: str, path: str, n: int, staged: bool = True, match: str | None = None) -> bool:
    """Whether line ``n`` of ``path`` is only the SHA-256 of a file the same commit's repo holds, checked, not guessed:
    the whole line is ``"<file>": "<64 hex digits>"`` (a manifest of a copied folder), the file is named from the
    manifest's folder, and its bytes give that very digest. A digest that does not match, or that names no file, is
    judged as any value: a key of 64 hex digits stays refused, whatever name is written before it. ``match``:
    gitleaks' own redacted text, which must be this line's. Nothing passes under a strict folder."""
    if secretscan.strict(path):
        return False
    top = _git_out(repo, "rev-parse", "--show-toplevel").strip() or repo
    raw = _blob(repo, path, top, staged)
    if raw is None:
        return False
    text = raw.decode("utf-8", "replace")
    lines = text.split("\n")
    # the scanners must count the lines as this does: a form feed or a U+2028 makes a doubt, so the finding stands
    if len(text.splitlines()) != len(lines) - (not lines[-1]) or not 0 < n <= len(lines):
        return False
    m = _DIGEST_LINE.fullmatch(lines[n - 1])
    if not m or (match is not None and match not in lines[n - 1].replace(m[2], "REDACTED")):
        return False
    name = posixpath.normpath(posixpath.join(posixpath.dirname(path), m[1]))
    if posixpath.isabs(m[1]) or name.startswith("../") or name in ("..", "."):
        return False
    data = _blob(repo, name, top, staged)
    return data is not None and hashlib.sha256(data).hexdigest() == m[2]


def _without_digests(repo: str, hits: list[str], staged: bool) -> list[str]:
    """``hits`` (``file:line (rule)``) less those :func:`is_file_digest` proves to be a file's digest."""
    out, read = [], 0
    for hit in hits:
        m = _HIT.fullmatch(hit)
        if m and m[3] in DIGEST_RULES and read < DIGESTS_READ:
            read += 1
            if is_file_digest(repo, m[1], int(m[2]), staged):
                continue
        out.append(hit)
    return out


def _leak_is_digest(repo: str, f: dict) -> bool:
    """:func:`is_file_digest` for one finding of gitleaks' report on the index."""
    n, match = f.get("StartLine"), f.get("Match")
    return (f.get("RuleID") in DIGEST_RULES and isinstance(n, int) and f.get("EndLine") == n
            and isinstance(match, str) and "REDACTED" in match
            and is_file_digest(repo, str(f.get("File")), n, match=match))


class Leak(str):
    """A hit of gitleaks, ``file:line (rule)``, and what its report says of it."""
    found: dict = {}


def _leak(f: dict) -> Leak:
    hit = Leak(f"{f.get('File')}:{f.get('StartLine')} ({f.get('RuleID')})")
    hit.found = f
    return hit


HELD_FILES = 50   # the most files of a merged branch a commit's findings are compared with; past it they stay


class Merged:
    """What the branches a merge in progress brings (``heads``) already hold: a finding whose lines are, word for word
    and in one run, in the same file of one of them came with that branch and is not the session's. Matched by the
    lines' content, never by their number, which the merge moves. Nothing is held under a strict folder, nor when git
    does not show the parent's file: the finding stays, as in a commit that is no merge."""

    def __init__(self, repo: str, heads: list[str]):
        self.repo, self.heads = repo, heads
        self.files: dict[tuple[str, str], list[str]] = {}
        self.staged: dict[str, dict[int, str]] | None = None

    def _lines(self, head: str, path: str) -> list[str]:
        """The lines of ``path`` in ``head``, as brain.diffs gives a diff's; [] when they cannot be read whole."""
        key = (head, path)
        if key not in self.files:
            if len(self.files) >= HELD_FILES * len(self.heads):
                return []
            try:
                text = _git_out(self.repo, "cat-file", "blob", f"{head}:{path}", strict=True)
            except (GuardError, ValueError):   # no such file there, no such commit, git failed
                text = ""
            self.files[key] = [line.removesuffix("\r") for line in text.split("\n")] if text else []
        return self.files[key]

    def holds(self, path: str, rows: dict[int, str], first: int, last: int) -> bool:
        """Whether the added lines ``first`` to ``last`` of ``path`` (``rows``: number -> text) are a merged branch's.
        The line that opens a private key says nothing of the key: it is compared with its block, to its END line."""
        if secretscan.strict(path):
            return False
        block: list[str] = []
        n, inside = first, False
        while n <= last or inside:
            text = rows.get(n)
            if text is None or "\ufffd" in text:   # not an added line, or bytes that are no text: nothing is proved
                return False
            block.append(text)
            inside = secretscan.in_pem(text, inside)
            n += 1
        for head in self.heads if block else ():
            lines, at = self._lines(head, path), -1
            for _ in range(lines.count(block[0])):
                at = lines.index(block[0], at + 1)
                if lines[at:at + len(block)] == block:
                    return True
        return False

    def leak(self, hit: str) -> bool:
        """:meth:`holds` for a hit of gitleaks on the index: its lines are read in the diff gitleaks reads (textconv
        included) and must carry the match it reports, its secret redacted: a wrong number waives nothing."""
        f = getattr(hit, "found", {})
        path, first, last, match = (f.get(k) for k in ("File", "StartLine", "EndLine", "Match"))
        if not (isinstance(path, str) and isinstance(first, int) and isinstance(last, int) and isinstance(match, str)):
            return False
        if self.staged is None:
            try:
                diff = _git_out(self.repo, *diffs.argv("diff", "--cached", "-U0", "--textconv"), strict=True)
            except GuardError:
                diff = ""
            self.staged = {name: dict(rows) for name, rows in diffs.added_lines(diff).items()}
        rows = self.staged.get(path, {})
        return (0 < first <= last and self.holds(path, rows, first, last)
                and _carries("\n".join(rows[n] for n in range(first, last + 1)), match))


def _carries(text: str, match: str) -> bool:
    """Whether ``text`` holds ``match``, a match of gitleaks with its secret redacted: the words kept around the
    secret, in order; when it keeps none (a token found by its own shape), a secret's shape by the built-in scan."""
    kept, at = match.replace("\r", "").split("REDACTED"), 0
    for words in kept:
        at = text.find(words, at)
        if at < 0:
            return False
        at += len(words)
    return len(kept) > 1 and (any(re.search(r"\w{3}", words) for words in kept) or bool(secretscan.find(text)))


def _merged(repo: str) -> Merged | None:
    """The branches that a merge in progress in ``repo`` brings; None when there is none, or when it cannot be read:
    the commit is then judged as any other."""
    try:
        heads = [h for h in _merge_heads(repo) if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", h)]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return Merged(repo, heads) if heads else None


def gitleaks(repo: str) -> list[str] | None:
    """gitleaks on the index of ``repo`` (``git --staged``, then the older ``protect --staged``): its hits, or None
    when it is not installed or fails. It is not started for an index that is HEAD's (``git add x && git commit`` in one
    call, judged before the add): it would read an empty diff, and its start alone, compiling its rules, is most of
    its time (0.5 s for nothing or for 200 lines, 1 s for 100,000; more on a loaded machine)."""
    exe = shutil.which("gitleaks")
    if not exe:
        return None
    try:
        if _run(["git", "diff", "--cached", "--quiet", "--no-ext-diff"], repo).returncode == 0:
            return []
    except (OSError, subprocess.SubprocessError):
        pass   # git does not say: gitleaks reads it
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        report = os.path.join(tmp, "report.json")
        for sub in (["git", "--staged"], ["protect", "--staged"]):
            try:
                r = _run([exe, *sub, "--redact", "--no-banner", "--exit-code", "1", "--report-format", "json",
                          "--report-path", report], repo, timeout=20)
            except (OSError, subprocess.SubprocessError):
                return None
            if r.returncode == 0:
                return []
            if r.returncode == 1 and os.path.exists(report):
                with open(report, encoding="utf-8") as fh:
                    found = json.load(fh) or []
                return [_leak(f) for i, f in enumerate(found) if i >= DIGESTS_READ or not _leak_is_digest(repo, f)]
    return None


class GuardError(RuntimeError):
    """A check could not read what it judges (git failed, timed out, or printed more than it reads): the call goes
    on and the error goes to ledger/errors.log, never a silent pass."""


GIT_CAP = 20 * MAX_FILE   # the most of a git command's output a check reads


def _words(args) -> list[str]:
    """git's arguments without what brain.diffs.argv adds, for a message."""
    return diffs.shown(args)


def _git_out(repo: str, *args: str, strict: bool = False) -> str:
    """git's output in ``repo``; '' when it fails, or, ``strict``, a GuardError then and when the output is cut."""
    try:
        r = _run(["git", *args], repo)
    except (OSError, subprocess.SubprocessError) as exc:
        if strict:
            raise GuardError(f"git {_words(args)[0]} in {repo}: {exc}") from exc
        return ""
    if strict and (r.returncode or len(r.stdout) > GIT_CAP):
        why = f"exit {r.returncode}" if r.returncode else f"over {GIT_CAP} bytes, not read whole"
        raise GuardError(f"git {' '.join(_words(args)[:3])} in {repo}: {why}")
    return r.stdout[:GIT_CAP].decode("utf-8", "replace") if r.returncode == 0 else ""


def _is_worktree(repo: str) -> bool:
    """Whether ``repo`` is inside a git worktree. False, quietly, for a missing folder, git's 'not a git repository'
    (a folder whose git init comes later in the call) and a .git folder (rev-parse says false); any other failure
    (git missing from PATH, a timeout, dubious ownership) is a GuardError, never a silent pass. git's messages are
    read in English (LC_ALL=C)."""
    if not os.path.isdir(repo):
        return False
    try:
        r = _run(["git", "rev-parse", "--is-inside-work-tree"], repo,
                 env={**os.environ, "LC_ALL": "C", "LANGUAGE": "C"})
    except (OSError, subprocess.SubprocessError) as exc:
        raise GuardError(f"git rev-parse in {repo}: {exc}") from exc
    if r.returncode == 0:
        return r.stdout.strip() == b"true"
    if b"not a git repository" in r.stderr.lower():
        return False
    why = r.stderr.decode("utf-8", "replace").strip().splitlines()[:1]
    raise GuardError(f"git rev-parse in {repo}: exit {r.returncode}{': ' + why[0] if why else ''}")


class Forced(str):
    """A pathspec of a ``git add -f``: its ignored files are staged too."""


def staged_new(repo: str, specs: list[str], full: bool = True, strict: bool = False) -> list[str]:
    """The files git does not track yet that a git add of ``specs`` stages, ignored ones only under a
    :class:`Forced` spec; from the repo's top with ``full``, else from ``repo``."""
    out: list[str] = []
    for force in (False, True):
        some = [s for s in specs if isinstance(s, Forced) is force]
        if some:
            out += _git_out(repo, "ls-files", "--others", *([] if force else ["--exclude-standard"]),
                            *(["--full-name"] if full else []), "-z", "--", *some, strict=strict).split("\0")
    return [n for n in dict.fromkeys(out) if n]


def commit_secrets(repo: str, specs: list[str], every_tracked: bool, untracked: list[str] | None = None,
                   merging: bool = True) -> list[str]:
    """The secrets a commit in ``repo`` would record: the index, plus ``specs`` (paths a git add before it stages,
    or the commit names) or every tracked change (commit -a), and the untracked files a git add stages
    (``untracked``: its paths; default ``specs``). During a merge, a line that a merged branch's own file holds is not
    the session's (:class:`Merged`); not ``merging``: a merge in progress now is over when the commit runs."""
    untracked = specs if untracked is None else untracked
    merged = _merged(repo) if merging else None
    staged = gitleaks(repo)
    if staged is None:
        staged = _without_digests(repo, scan_diff(_git_out(repo, *diffs.argv("diff", "--cached", "-U0")), merged), True)
    else:   # gitleaks honours gitleaks:allow everywhere: the strict folders are read by the built-in scan too
        staged = [hit for hit in staged if not (merged and merged.leak(hit))]
        staged += scan_diff(_git_out(repo, *diffs.argv("diff", "--cached", "-U0", "--",
                                                       *(f":(top){d}" for d in secretscan.STRICT))))
    hits = list(staged)
    if specs or every_tracked:
        hits += _without_digests(repo, scan_diff(_git_out(repo, *diffs.argv("diff", "-U0", "HEAD", "--", *specs)),
                                                 merged), False)
    if untracked:   # by their path from the top, so that a strict folder is one from a subfolder too
        top = _git_out(repo, "rev-parse", "--show-toplevel").strip() or repo
        for name in staged_new(repo, untracked):
            hits += _without_digests(repo, scan_text(name, _read_file(name, top)), False)
    return list(dict.fromkeys(hits))


CONTINUES = {"merge", "rebase", "cherry-pick", "revert", "am"}   # git SUB --continue commits what the index holds
# git's commands that leave a merge in progress as it is: after any other in the same call (merge --quit, reset, a
# first commit), a commit's secrets are judged as those of a commit that is no merge
KEEP_MERGE = {"add", "stage", "rm", "mv", "status", "diff", "log", "show", "ls-files", "rev-parse", "fetch"}
COMMIT_VALUES = "mFCct"   # git commit's short options that take a value; its long ones:
COMMIT_LONGS = {"--message", "--file", "--reuse-message", "--reedit-message", "--fixup", "--squash", "--author",
                "--date", "--template", "--cleanup", "--trailer"}
WHOLE_TREE = ":/"   # the pathspec of the whole worktree, from any of its folders


class Commit(NamedTuple):
    """A git commit (or SUB --continue) of a call: its folder, what it is, the pathspecs it records from the working
    tree (a git add's before it, its own), commit -a, the pathspecs whose untracked files a git add stages, whether a
    merge in progress when the call starts still is when it runs (KEEP_MERGE)."""
    repo: str
    what: str
    specs: list[str]
    every: bool
    untracked: list[str]
    merging: bool = True


def _pathspec(spec: str, d: str) -> str | None:
    """A pathspec as the guard's git commands read it from any folder: a path, from ``d``; :/x as is; an exclusion
    (:!x, :^x, :(exclude)x) None (dropped: more is read, never less); any other magic the whole worktree."""
    if not spec.startswith(":"):
        return _path(spec, d)
    if re.match(r"^:(?:[!^]|\([^)]*\bexclude\b)", spec):
        return None
    return spec if spec.startswith(":/") else WHOLE_TREE


def _operands(args: list[str], shorts: str = "", longs=()) -> tuple[list[str], list[str]]:
    """(operands, options) of git SUB's ``args``: a short option of ``shorts`` takes the rest of its cluster or the
    next word, a long one of ``longs`` its =value or the next word; -- ends the options."""
    pos, opts, i = [], [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return pos + args[i + 1:], opts
        if a.startswith("-") and len(a) > 1:
            opts.append(a)
            k = next((j for j in range(1, len(a)) if a[j] in shorts), None) if not a.startswith("--") else None
            i += 2 if (k is not None and k == len(a) - 1) or ("=" not in a and a in longs) else 1
        else:
            pos.append(a)
            i += 1
    return pos, opts


def _named_specs(pos: list[str], opts: list[str], d: str) -> list[str]:
    """The pathspecs of ``pos``, read by _pathspec; the whole worktree when only exclusions remain or the list comes
    from a file (--pathspec-from-file)."""
    specs = [s for s in (_pathspec(p, d) for p in pos) if s]
    from_file = any(o.startswith("--pathspec-from-file") for o in opts)
    return [WHOLE_TREE] if from_file or (pos and not specs) else specs


def _add_specs(args: list[str], d: str) -> tuple[list[str], list[str]]:
    """(the pathspecs a git add stages, those whose untracked files it stages too). With no pathspec, git add -A, -u
    and -p take the whole worktree from any folder (git 2.0); -u and -p stage no untracked file; -f stages the ignored
    ones too (:class:`Forced`)."""
    pos, opts = _operands(args)
    specs = _named_specs(pos, opts, d) or [WHOLE_TREE]
    tracked = any(o in ("--update", "--patch") or re.match(r"^-[A-Za-z]*[up]", o) for o in opts)
    force = any(re.match(r"^(?:--f(?:o|or|orc|orce)?|-[A-Za-z]*f[A-Za-z]*)$", o) for o in opts)
    return specs, [] if tracked else [Forced(s) for s in specs] if force else specs


def _continues(sub: str, args: list[str]) -> bool:
    """Whether git ``sub`` goes on and commits what the index holds: --continue, cut short as git allows, and am's
    other names for it, -r (alone or among other letters and digits: -3r) and --resolved."""
    opts = args[:args.index("--")] if "--" in args else args
    return sub in CONTINUES and any(
        (len(a) > 3 and "--continue".startswith(a))
        or (sub == "am" and ((len(a) > 7 and "--resolved".startswith(a)) or re.match(r"^-[A-Za-z0-9]*r", a)))
        for a in opts)


def _commits(cmds: list[tuple[list[str], str]], continues: bool = False):
    """A Commit for each git commit of ``cmds``, and, with ``continues``, each git merge|rebase|cherry-pick|revert|am
    --continue (:func:`_continues`): what a git add earlier in the call stages, the commit's own pathspecs (git commit -m x path records
    that path's working tree), commit -a."""
    added: list[str] = []
    untracked: list[str] = []
    merging = True
    for words, d in cmds:
        if _prog(words[0]) != "git":
            continue
        parts = git_parts(words, d)
        if not parts:
            continue
        d, sub, args = parts
        still, merging = merging, merging and sub in KEEP_MERGE
        if sub in ("add", "stage"):   # git stage is git add
            specs, new = _add_specs(args, d)
            added, untracked = added + specs, untracked + new
        elif sub == "commit" and "--help" not in args:
            pos, opts = _operands(args, COMMIT_VALUES, COMMIT_LONGS)
            every = any(re.match(r"^-[A-Za-z]*a[A-Za-z]*$", a) or a == "--all" for a in opts)
            yield Commit(d, "git commit", added + _named_specs(pos, opts, d), every, list(untracked), still)
        elif continues and _continues(sub, args):
            yield Commit(d, f"git {sub} --continue", list(added), False, list(untracked), still)


def _pushes(cmds: list[tuple[list[str], str]]):
    """(words, folder, git push's arguments) for each git push of ``cmds`` (not its -h or --help)."""
    for words, d in cmds:
        if _prog(words[0]) != "git":
            continue
        parts = git_parts(words, d)
        if parts and parts[1] == "push" and "-h" not in parts[2] and "--help" not in parts[2]:
            yield words, parts[0], parts[2]


def check_config(cmds: list[tuple[list[str], str]]) -> str | None:
    """The public and secrets checks fail closed (COMPAT-4, wi-brain-guards-fail-closed): a git commit (a
    --continue too) or git push is refused while the configuration they read is unexpected (config.unexpected), the reason naming the fix. Only
    then is config.json read: every other call never pays for it."""
    what = next((c.what for c in _commits(cmds, continues=True)), None) or next(("git push" for _ in _pushes(cmds)), None)
    if not what:
        return None
    why = config.unexpected()
    if not why:
        return None
    return (f"{what} refused: the public and secrets checks cannot trust the configuration, so they fail closed: "
            f"{why}")


def check_secrets(cmds: list[tuple[list[str], str]]) -> str | None:
    for c in _commits(cmds, continues=True):
        hits = commit_secrets(c.repo, c.specs, c.every, c.untracked, c.merging)
        if hits:
            more = f" and {len(hits) - 1} more" if len(hits) > 1 else ""
            return (f"{c.what} refused: {hits[0]}{more} looks like a secret; take it out of the commit "
                    f"({config.owner_of()} adds keys themself), or end a false positive's line with a "
                    "gitleaks:allow comment")
    return None


# --- conflict markers in what a commit records (wi-brain-guard-conflict-markers) ------------------------------------

# The diff the markers check reads: one line of context (a heading's line above), renames found whatever diff.renames
# says (a moved file adds no line), and only the files whose changes hold a line that starts like a marker (-G, the
# same in basic and extended regex), so a big data file never fills the output.
MARKER_DIFF = ("-U1", "-M", "-G^[<=>|][<=>|][<=>|][<=>|][<=>|][<=>|][<=>|]")


def _head(repo: str) -> str:
    """HEAD, or before the first commit the empty tree."""
    if _git_out(repo, "rev-parse", "--verify", "--quiet", "HEAD").strip():
        return "HEAD"
    return _git_out(repo, "hash-object", "-t", "tree", "--stdin", strict=True).strip()


def _merge_heads(repo: str) -> list[str]:
    """The commits a merge in progress in ``repo`` merges (.git/MERGE_HEAD), else []."""
    name = _git_out(repo, "rev-parse", "--git-path", "MERGE_HEAD").strip()
    try:
        with open(_path(name, repo), encoding="utf-8") as fh:
            return [line.strip() for line in fh if line.strip()]
    except OSError:   # no merge in progress (or no repo: name is '', the folder itself)
        return []


def _added_markers(repo: str, cached: bool, specs: list[str]) -> list[str]:
    """The markers the added lines of the index (``cached``) or of ``specs``' working tree bring against HEAD, and,
    during a merge, against every commit it merges too: a line the merged branch already holds is not the session's
    (a combined diff's rule)."""
    hits: list[str] | None = None
    for base in (_head(repo), *_merge_heads(repo)):
        diff = _git_out(repo, *diffs.argv("diff", *(["--cached"] if cached else []), *MARKER_DIFF, base, "--",
                                          *specs), strict=True)
        found = markers.scan_diff(diff)
        hits = found if hits is None else [h for h in hits if h in set(found)]
    return hits or []


def _file_markers(name: str, repo: str) -> list[str]:
    """The markers of the untracked file ``name`` (from ``repo``), read as it goes whatever its size; a binary file
    (a NUL in its first 8000 bytes) has none, as in a diff, nor has a link to no regular file (a FIFO would block)."""
    p = _path(name, repo)
    if not os.path.isfile(p):
        return []
    try:
        with open(p, "rb") as fh:
            if b"\0" in fh.read(8000):
                return []
        with open(p, encoding="utf-8", errors="replace") as fh:
            return markers.scan_lines(name, fh)
    except OSError:
        return []


def commit_markers(repo: str, specs: list[str], every_tracked: bool, untracked: list[str] | None = None) -> list[str]:
    """The conflict markers (brain.markers) a commit in ``repo`` would record: the added lines of the index, plus
    ``specs`` (paths a git add before it stages, or the commit names) or every tracked change (commit -a), and the
    untracked files a git add stages (``untracked``: its paths; default ``specs``). During a merge, a line counts only
    when it is new against every parent. What git cannot show is a GuardError (logged), never a silent pass; a folder
    that is not yet a repo when the guard runs (missing, or its git init later in the call) has nothing to read, as
    for git itself (_is_worktree)."""
    untracked = specs if untracked is None else untracked
    if not _is_worktree(repo):
        return []
    hits = _added_markers(repo, True, [])
    if specs or every_tracked:
        hits += _added_markers(repo, False, specs)
    if untracked:
        for name in staged_new(repo, untracked, full=False, strict=True):
            hits += _file_markers(name, repo)
    return list(dict.fromkeys(hits))


def check_markers(cmds: list[tuple[list[str], str]]) -> str | None:
    for c in _commits(cmds, continues=True):
        d, what = c.repo, c.what
        hits = commit_markers(d, c.specs, c.every, c.untracked)
        if hits:
            more = f" and {len(hits) - 1} more" if len(hits) > 1 else ""
            return (f"{what} refused: {hits[0]}{more} adds a conflict marker (<<<<<<<, ======= or >>>>>>>); finish "
                    "the merge in that file, git add it, then commit (a test's data goes under a fixtures folder)")
    return None


def check_generated(cmds: list[tuple[list[str], str]], cfg=None) -> str | None:
    """The generated-files guard (brain.generatedguard, wi-brain-generated-files-guard): a commit that records a file
    the views' one writer writes, refused under config.json guards.generated."""
    if not any(_prog(words[0]) == "git" for words, _ in cmds):
        return None   # the cheap test first: the module only for a call that runs git
    from . import generatedguard   # it imports this module
    return generatedguard.check(cmds, cfg)


# --- pushes to a public repo -------------------------------------------------------------------------------------

PUSH_VALUE_OPTS = {"--repo", "-o", "--push-option", "--receive-pack", "--exec", "--recurse-submodules"}


def _takes_value(arg: str, name: str) -> bool:
    """Whether git push's option ``arg`` (``name``: its long option spelled out) takes the next argument as its
    value: one of PUSH_VALUE_OPTS, or a group of short options that ends on its first ``o`` (``-uo VALUE``)."""
    return name in PUSH_VALUE_OPTS or (not arg.startswith("--") and len(arg) > 2 and arg.find("o") == len(arg) - 1)


def _push_target(args: list[str]) -> tuple[str, list[str], set[str]]:
    """(remote or URL, refspecs, flags) of git push's arguments; '' when no remote is named."""
    pos, flags, repo, i = [], set(), "", 0
    while i < len(args):
        a = args[i]
        name, eq, val = a.partition("=")
        if a == "--":
            pos += args[i + 1:]
            break
        if a.startswith("-"):
            flags.add(name)
            name = floor.long_option(name)   # git takes an unambiguous prefix of a long option (--rep x)
            if name == "--repo":
                repo = val if eq else (args[i + 1] if i + 1 < len(args) else "")
            i += _takes_value(a, name) and not eq
        else:
            pos.append(a)
        i += 1
    remote = repo or (pos[0] if pos else "")
    return remote, pos[1:] if pos and not repo else pos, flags


def _push_commits(repo: str, refspecs: list[str], flags: set[str]) -> list[tuple[str, str]]:
    """(ref, commit sha) of what a push sends: the refspecs' sources, every branch (--all, --mirror), the tags
    (--tags, --follow-tags), else HEAD. A deletion (``:ref``, --delete) sends nothing."""
    if "--delete" in flags or "-d" in flags:
        return []
    refs = [s.lstrip("+").split(":", 1)[0] for s in refspecs]
    refs = [r for r in refs if r] if refspecs else ["HEAD"]
    if flags & {"--all", "--mirror", "--branches"}:
        refs += _git_out(repo, "for-each-ref", "--format=%(refname)", "refs/heads").split()
    if flags & {"--tags", "--follow-tags", "--mirror"}:
        refs += _git_out(repo, "for-each-ref", "--format=%(refname)", "refs/tags").split()
    out = []
    for ref in dict.fromkeys(refs):
        sha = _git_out(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").strip()
        if sha:
            out.append((ref, sha))
    return out


def _public_push(d: str, args: list[str], cfg) -> tuple[str, str, list[str], set[str]] | None:
    """(slug, remote, refspecs, flags) of a git push run in ``d`` with ``args`` when it goes to a public repo of
    config.json ``public.repos`` (the remote named or given as a URL, else the branch's push remote or upstream,
    else origin); None for any other repo."""
    remote, refspecs, flags = _push_target(args)
    if not remote:
        branch = _git_out(d, "rev-parse", "--abbrev-ref", "HEAD").strip()
        remote = _git_out(d, "config", f"branch.{branch}.pushRemote").strip() or \
            _git_out(d, "config", f"branch.{branch}.remote").strip() or "origin"
    url = remote if re.search(r"[:/]", remote) else _git_out(d, "remote", "get-url", "--push", remote).strip()
    slug = public.repo_slug(url)
    return (slug, remote, refspecs, flags) if public.is_public(slug, cfg) else None


def check_public(cmds: list[tuple[list[str], str]]) -> str | None:
    cfg = None
    for words, d, args in _pushes(cmds):
        cfg = cfg or config.load()
        if not public.public_repos(cfg):
            return None
        target = _public_push(d, args, cfg)
        if target is None:
            continue
        slug, _, refspecs, flags = target
        # a stamp counts only under the key it was made with: this engine, these rules, gitleaks as now
        # (wi-brain-public-stamp-binding)
        missing = [(ref, sha, why) for ref, sha in _push_commits(d, refspecs, flags)
                   if (why := public.stamp_refusal(slug, sha, cfg))]
        if missing:
            ref, sha, why = missing[0]
            more = f" and {len(missing) - 1} more" if len(missing) > 1 else ""
            fix = ("run brain check --public --history" if why == public.NO_STAMP else
                   "rerun brain check --public --history (the stamp is not valid under this ruleset)")
            return (f"git push refused: {slug} is a public repo (config.json public.repos) and {ref} ({sha[:8]}){more} "
                    f"{why}; {fix} in {d}, take out what it finds, then push again"
                    + (CHAIN_HINT if _checks_first(cmds, words) else ""))
    return None


CHAIN_HINT = (" (this call runs brain check --public before the push, but the guard judges the whole call before "
              "anything in it runs: run the check in one call and git push in the next)")


def _checks_first(cmds: list[tuple[list[str], str]], push: list[str]) -> bool:
    """A ``brain ... check ... --public`` among the calls before the push ``push``."""
    for words, _ in cmds:
        if words is push:
            return False
        prog = _prog(words[0])
        brain = prog == "brain" or (prog in ("python", "python3", "py") and "brain" in words[1:3])
        if brain and "check" in words and "--public" in words:
            return True
    return False


# --- the private text a push to a public repo sends: advice (wi-brain-private-text-prepush) ----------------------

PRIVATE_TEXT_SHOWN = 5   # the passages a note names; it counts the rest


def private_text_note(payload: dict) -> str | None:
    """Advice, never a refusal, for a git push to a public repo: the passages of 8 words or more that what it sends
    (the added lines of its commits that the remote has not, :data:`PRIVATE_TEXT_COMMITS` commits at most) shares
    with the owner's rules and notes on this machine (brain.privatetext's hashed index, cached), so that a sentence
    copied from them is reworded in its PR, not at the release. A file under public.allow is not read; tag messages
    and git notes are not either. None when the push adds no line, goes elsewhere, the brain has no rules or notes
    here, or BRAIN_GUARD_ALLOW holds public:private-text (the owner's way to turn the advice off)."""
    command, cwd, powershell = _shell_call(payload)
    if "push" not in command or "public:private-text" in allowed():
        return None
    found, cfg, idx = [], None, None
    for _, d, args in _pushes(calls(command, cwd, powershell)):
        cfg = cfg or config.load()
        target = _public_push(d, args, cfg) if public.public_repos(cfg) else None
        if target is None:
            continue
        slug, remote, refspecs, flags = target
        added = _pushed_lines(d, remote, [sha for _, sha in _push_commits(d, refspecs, flags)], cfg)
        if not added:
            continue
        from . import privatetext
        idx = privatetext.hashed_index(cfg) if idx is None else idx
        if not idx:
            return None
        found += [(path, line, src) for path, rows in added.items() for line, src in _scan_runs(rows, idx)]
    return _private_text_message(list(dict.fromkeys(found))) if found else None


def _shell_call(payload: dict) -> tuple[str, str, bool]:
    """(command, folder, PowerShell or not) of a shell call, a Monitor call or a Terminal panel command (shell_of); ''
    for any other tool."""
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input") or {}
    cwd = payload.get("cwd") or os.getcwd()
    if TERMINAL_TOOL.match(tool):
        cwd = _path(inp["cwd"], cwd) if isinstance(inp.get("cwd"), str) and inp["cwd"] else cwd
    tool = shell_of(tool)
    command = (inp.get("command") or "") if tool in SHELL_TOOLS else ""
    return str(command), cwd, tool == "PowerShell"


def _private_text_message(found: list[tuple[str, int, str]]) -> str:
    shown = "; ".join(f"{path}:{line} (from {src})" for path, line, src in found[:PRIVATE_TEXT_SHOWN])
    more = f"; and {len(found) - PRIVATE_TEXT_SHOWN} more" if len(found) > PRIVATE_TEXT_SHOWN else ""
    return (f"brain guard, advice (nothing refused): this push sends {len(found)} passage(s) of 8 words or more that "
            f"the owner's rules or notes on this machine hold: {shown}{more}. Reword them in your own words in this "
            "PR, before the tag's check refuses them (brain check --public --private-text lists them all).")


PRIVATE_TEXT_COMMITS = 500   # the most commits one push's advice reads (a first push of a long history)


def _excluded(repo: str, remote: str) -> list[str]:
    """git log's --not side: the remote-tracking refs of ``remote``, or, for a URL, of the remotes whose push URL names
    the same repo (none: nothing excluded, the scan bounded by PRIVATE_TEXT_COMMITS)."""
    if not re.search(r"[:/]", remote):
        return [f"--remotes={remote}"]
    slug = public.repo_slug(remote)
    return [f"--remotes={name}" for name in _git_out(repo, "remote").split()
            if public.repo_slug(_git_out(repo, "remote", "get-url", "--push", name).strip()) == slug]


def _pushed_lines(repo: str, remote: str, shas: list[str], cfg) -> dict[str, list[tuple[int, str]]]:
    """path -> (line, text) of the lines the commits ``shas`` add that ``remote`` has not, the files under
    public.allow left out; git's own diff options neutralised (brain.diffs.argv), the log strict (an error or a
    timeout is logged by the caller, never read as nothing to say)."""
    if not shas:
        return {}
    allow = [boundary_glob(g) for g in config.allowed(cfg)]
    exclude = _excluded(repo, remote)
    diff = _git_out(repo, *diffs.argv("log", "-p", "--format=", "-U0", f"--max-count={PRIVATE_TEXT_COMMITS}",
                                      *shas, *(["--not", *exclude] if exclude else [])), strict=True)
    return {path: rows for path, rows in diffs.added_lines(diff).items() if not any(rx.match(path) for rx in allow)}


def boundary_glob(glob: str):
    from . import boundary   # here: the guard hook imports it only for a push to a public repo
    return boundary.glob_regex(glob)


def _scan_runs(rows: list[tuple[int, str]], idx: dict) -> list[tuple[int, str]]:
    """(line, source) of each copied passage in ``rows``, scanned run by run of consecutive line numbers: two hunks
    never join into one sentence. ``rows`` come from git log, newest commit first: a line number keeps its newest
    text, and lines added by several commits are read in their order in the file."""
    from . import privatetext
    newest: dict[int, str] = {}
    for line, text in rows:
        newest.setdefault(line, text)
    out, run = [], []
    for row in sorted(newest.items()) + [(None, "")]:
        if run and (row[0] is None or row[0] != run[-1][0] + 1):
            out += [(run[line - 1][0] if 0 < line <= len(run) else run[0][0], src)
                    for line, src in privatetext.scan("\n".join(t for _, t in run), idx)]
            run = []
        if row[0] is not None:
            run.append(row)
    return out


# --- what a commit to a public repo records (the lesson les-brain-owner-name-in-fixtures) ------------------------

def added_lines(diff: str) -> dict[str, list[tuple[int, str]]]:
    """path -> (line number, text) of each added line of a unified diff (brain.diffs, the engine's one reader)."""
    return diffs.added_lines(diff)


def push_slug(repo: str) -> str:
    """owner/name of the remote a checkout's branch pushes to: its pushRemote, else its remote, else origin (not any
    remote: a private fork's public upstream is not where it pushes)."""
    branch = _git_out(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    remote = _git_out(repo, "config", f"branch.{branch}.pushRemote").strip() or \
        _git_out(repo, "config", f"branch.{branch}.remote").strip() or "origin"
    return public.repo_slug(_git_out(repo, "remote", "get-url", "--push", remote).strip())


def commit_public(repo: str, specs: list[str], every_tracked: bool,
                  untracked: list[str] | None = None) -> tuple[str, list[str]]:
    """(the public repo, the findings) of what a commit in ``repo`` would record when the remote its branch pushes to
    is a public repo: brain.public's line checks (denied terms, e-mail addresses, home folders, public.patterns) and
    file checks on the added lines of the index, plus ``specs`` or commit -a's changes, and the untracked files a git
    add stages (``untracked``: its paths; default ``specs``)."""
    cfg = config.load()
    if not public.public_repos(cfg):
        return "", []
    slug = push_slug(repo)
    if not public.is_public(slug, cfg):
        return "", []
    untracked = specs if untracked is None else untracked
    r = public.rules(cfg, slug, quick=True)
    texts = [_git_out(repo, *diffs.argv("diff", "-U0", "--no-renames", "--cached"))]
    if specs or every_tracked:
        texts.append(_git_out(repo, *diffs.argv("diff", "-U0", "--no-renames", "HEAD", "--", *specs)))
    found: list[public.Finding] = []
    for text in texts:
        for path, lines in added_lines(text).items():
            found += [f for f in [public.file_finding(path, r)] if f] + public.scan_lines(path, lines, r)
    found += _untracked_findings(repo, untracked, r) if untracked else []
    return slug, list(dict.fromkeys(f.text() for f in found if f.check != "secret"))   # secrets: check_secrets


def _untracked_findings(repo: str, specs: list[str], r) -> list:
    """brain.public's file and line checks on the untracked files of ``specs``, each by its path in the repo (so
    public.allow matches from a subfolder too)."""
    top = _git_out(repo, "rev-parse", "--show-toplevel").strip() or repo
    found = []
    for name in staged_new(repo, specs):
        found += [f for f in [public.file_finding(name, r)] if f]
        found += public.scan_lines(name, enumerate(_read_file(name, top).splitlines(), 1), r)
    return found


def check_public_commit(cmds: list[tuple[list[str], str]]) -> str | None:
    for c in _commits(cmds):
        d, what = c.repo, c.what
        slug, hits = commit_public(d, c.specs, c.every, c.untracked)
        if hits:
            more = f" and {len(hits) - 1} more" if len(hits) > 1 else ""
            return (f"{what} refused: {hits[0]}{more}; {slug} is a public repo (config.json public.repos): take it "
                    "out (a test names invented people and repos), or except the file in config.json public.allow")
    return None


def check_public_text(cmds: list[tuple[list[str], str]], powershell: bool = False, command: str = "",
                      cwd: str = "") -> str | None:
    """The public text guard (brain.publictext, wi-brain-owner-name-in-public): a commit's message or a pull request's
    text that holds a private term, for a repo of config.json public.repos, once public.message_guard is on. ``cwd``:
    the folder the call starts in."""
    bare = re.sub(r"[\\\"'`^\r\n]", "", command.lower())   # g\it, "g"it: the shell runs git
    if "git" not in bare and "gh" not in bare:
        return None   # the cheap test first: the module only for a call that may run git or gh
    from . import publictext   # it imports this module
    return publictext.check(cmds, powershell, command, cwd=cwd)


# --- the boundary of what a commit records (wi-brain-staged-boundary-check) ---------------------------------------

def commit_boundary(repo: str, specs: list[str], every_tracked: bool,
                    untracked: list[str] | None = None) -> list[str]:
    """The boundary errors (brain.boundary's staged report) of what a commit in ``repo`` would record, in a checkout
    with a boundary.yaml at its top: the index, plus ``specs`` (paths a git add before it stages, or the commit
    names) or every tracked change (commit -a), and the untracked files a git add stages (``untracked``: its paths;
    default ``specs``), those read from the working tree. [] in any other folder, and before the git init."""
    from . import boundary   # here: only a commit in a repo with a boundary.yaml pays for it
    untracked = specs if untracked is None else untracked
    if not _is_worktree(repo):
        return []
    top = _git_out(repo, "rev-parse", "--show-toplevel", strict=True).strip()
    if not os.path.isfile(os.path.join(top, boundary.FILE)) and \
            not _git_out(top, "ls-files", "--", boundary.FILE, strict=True).strip():
        return []
    worktree: list[tuple[str, str]] = []
    if specs or every_tracked:   # the working tree's changes: against HEAD, or before the first commit the index
        base = ["HEAD"] if boundary.has_head(Path(top)) else []
        worktree += boundary.name_status(_git_out(repo, "diff", "--name-status", "-z", "-M", "--no-ext-diff",
                                                  f"--diff-filter={boundary.STAGED_FILTER}", *base, "--", *specs,
                                                  strict=True))
    if untracked:
        worktree += [(n, n) for n in staged_new(repo, untracked, strict=True)]
    try:
        return boundary.staged_errors(boundary.staged_report(Path(top), worktree=worktree))
    except boundary.BoundaryError as exc:
        return [str(exc)]


def check_boundary(cmds: list[tuple[list[str], str]]) -> str | None:
    for c in _commits(cmds):
        hits = commit_boundary(c.repo, c.specs, c.every, c.untracked)
        if hits:
            more = f" and {len(hits) - 1} more" if len(hits) > 1 else ""
            return (f"{c.what} refused: {hits[0]}{more}; boundary.yaml gives every file the commit records a side "
                    "(brain boundary --staged lists them): add the file's rule to boundary.yaml in the same commit, "
                    "or leave the file out")
    return None


# --- heredocs with a doubled backslash (a warning; the lesson les-brain-heredoc-backslashes) ----------------------

_HEREDOC = lazyre.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
_FEEDS = lazyre.compile(r"(?:^|[|;&\s])(?:python[0-9.]*|py|node|perl|ruby|bash|sh|pwsh)(?:\s+-\S*)*\s*(?:-|<<)|"
                        r"(?:^|\s)(?:cat|tee)\b|\s>>?\s*\S")
HEREDOC_NOTE = ("brain guard, a warning (nothing refused): this heredoc holds a doubled backslash, and through the "
                "Bash tool on Windows a doubled backslash has arrived single (a regex that never matched, a \\n that "
                "became a newline, a replace that matched nothing). Write the file with Write or Edit instead, or "
                "check its bytes after (od -c, or run what it wrote).")


def heredoc_note(payload: dict, windows: bool | None = None) -> str | None:
    """The warning for a Bash call whose heredoc body holds a doubled backslash and whose first line writes a file or
    feeds an interpreter (python -, node -, cat > f, tee f), on Windows (``windows``: os.name == 'nt')."""
    if not (os.name == "nt" if windows is None else windows) or payload.get("tool_name") != "Bash":
        return None
    command = str((payload.get("tool_input") or {}).get("command") or "")
    first, _, body = command.partition("\n")
    m = _HEREDOC.search(first)
    if not m or "\\\\" not in body.split(f"\n{m.group(2)}", 1)[0]:
        return None
    return HEREDOC_NOTE if _FEEDS.search(first) else None   # python3 <<'EOF' and python - <<'EOF' alike


# --- branch names ------------------------------------------------------------------------------------------------

# The engine's default list of allowed branch names, config.json's branches.allowed replacing it: an entry is a prefix
# ending in / (feat/: feat/<slug>) or a pattern whose <slug>, <host> and <date> stand for BRANCH_SHAPES.
BRANCHES = ("claude/<slug>", "memory/<host>/<date>", "feat/", "fix/", "docs/", "chore/", "test/", "perf/", "ops/",
            "notes/", "research/", "release/")
BRANCH_SHAPES = {"slug": r"[a-z0-9][a-z0-9._-]*", "host": r"[a-z0-9][a-z0-9-]*", "date": r"\d{4}-\d{2}-\d{2}"}
BRANCH_FREE = ("main", "master")   # a default branch's name passes whatever the list
_PLACEHOLDER = lazyre.compile(r"<([a-z]+)>")
CHECKOUT_NEW = ("-b", "-B", "--orphan")
SWITCH_NEW = ("-c", "-C", "--create", "--force-create", "--orphan")
WORKTREE_NEW = ("-b", "-B")
WORKTREE_VALUES = {"--reason"}
BRANCH_MOVE = ("-m", "-M", "--move", "-c", "-C", "--copy")
BRANCH_CREATE_OPTS = {"-f", "--force", "-t", "--track", "--no-track", "-q", "--quiet", "--recurse-submodules",
                      "--no-recurse-submodules", "--create-reflog"}   # the options a creation may carry; another one lists


def branch_rules() -> tuple[list[str], re.Pattern]:
    """(entries, their pattern): config.json's ``branches.allowed`` when it lists names, else :data:`BRANCHES`."""
    data = config.load().data
    given = (data.get("branches") or {}).get("allowed") if isinstance(data.get("branches"), dict) else None
    entries = [e for e in given if isinstance(e, str) and e] if isinstance(given, list) else []
    entries = entries or list(BRANCHES)
    alts = []
    for e in entries:
        e = e + "<slug>" if e.endswith("/") else e
        parts = _PLACEHOLDER.split(e)   # literal, name, literal, name, ..., literal
        alts.append("".join(re.escape(p) if i % 2 == 0 else BRANCH_SHAPES.get(p, BRANCH_SHAPES["slug"])
                            for i, p in enumerate(parts)))
    return entries, re.compile(f"(?:{'|'.join(alts)})")


def _new_value(args: list[str], names: tuple[str, ...]) -> str | None:
    """The value of the first option of ``names`` in ``args`` (-b NAME, -bNAME, --create NAME, --create=NAME), None
    when none is given; '' when it ends the arguments."""
    for i, a in enumerate(args):
        if a == "--":
            return None
        name, eq, val = a.partition("=")
        if a.startswith("--") and name in names:
            return val if eq else (args[i + 1] if i + 1 < len(args) else "")
        if a in names:
            return args[i + 1] if i + 1 < len(args) else ""
        if not a.startswith("--") and len(a) > 2 and a[:2] in names:
            return a[2:]
    return None


def _positional(args: list[str], values=()) -> list[str]:
    """The arguments that are not options (nor an option's value of ``values``), all of them after --."""
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return out + args[i + 1:]
        if a.startswith("-") and len(a) > 1:
            i += 2 if a in values else 1
            continue
        out.append(a)
        i += 1
    return out


def _git_branch_new(args: list[str]) -> str | None:
    """The new name of a git branch command: NAME [START] or -m|-c [OLD] NEW; None for a listing, a deletion or an
    upstream change."""
    move = any(a in BRANCH_MOVE for a in args)
    if any(a.startswith("-") and a.partition("=")[0] not in BRANCH_CREATE_OPTS | set(BRANCH_MOVE) for a in args
           if a != "--"):
        return None
    pos = _positional(args)
    if not pos:
        return None
    return pos[-1] if move else pos[0]


def branch_creations(cmds: list[tuple[list[str], str]]):
    """(what, name, folder, gh's --repo or '') for each command that gives a branch its name: git checkout
    -b|-B|--orphan, git switch -c|-C|--create|--force-create|--orphan, git worktree add -b|-B (and its branch named
    after the folder when no -b or --detach is given and no branch has that name), git branch NAME and -m|-c [OLD]
    NEW, and gh pr create's head branch (--head, else the folder's current branch). --help and -h pass."""
    for words, d in cmds:
        prog = _prog(words[0])
        if prog == "git":
            parts = git_parts(words, d)
            if not parts or "-h" in parts[2] or "--help" in parts[2]:
                continue
            d, sub, args = parts
            name = None
            if sub == "checkout":
                name = _new_value(args, CHECKOUT_NEW)
            elif sub == "switch":
                name = _new_value(args, SWITCH_NEW)
            elif sub == "branch":
                name = _git_branch_new(args)
            elif sub == "worktree" and args[:1] == ["add"]:
                name = _new_value(args[1:], WORKTREE_NEW)
                pos = _positional(args[1:], WORKTREE_VALUES | set(WORKTREE_NEW))
                if name is None and len(pos) == 1 and not {"-d", "--detach"} & set(args):
                    implicit = os.path.basename(pos[0].rstrip("\\/"))
                    if implicit and not _git_out(d, "rev-parse", "--verify", "--quiet", f"refs/heads/{implicit}"):
                        name = implicit
                sub = "worktree add"
            if name:
                yield f"git {sub}", name, d, ""
        elif prog == "gh" and words[1:3] in (["pr", "create"], ["pr", "new"]):   # gh pr new: create's alias
            args = words[3:]
            if "-h" in args or "--help" in args:
                continue
            head = _new_value(args, ("-H", "--head"))
            if head is None:
                head = _git_out(d, "rev-parse", "--abbrev-ref", "HEAD").strip()
            head = head.rpartition(":")[2]   # owner:branch
            if head and head != "HEAD":
                yield "gh pr create", head, d, _new_value(args, ("-R", "--repo")) or ""


def registered_repos() -> tuple[set[str], set[str]]:
    """(folders, owner/name slugs) of the registry's repos: each project's repos:, root and production checkouts, as
    their main checkouts' normalised folders (a registry read from a worktree resolves its root there), and the slugs
    of their origin remotes."""
    folders: set[str] = set()
    for p in projects.guarded():   # a project not loaded yet keeps its guards
        try:
            dirs = [r.path for r in projects.repos_of(p)] or [p.root]
        except projects.RepoError:
            dirs = [p.root, *p.production]
        folders |= {os.path.normcase(os.path.abspath(str(paths.main_checkout(x) or x))) for x in dirs
                    if os.path.isdir(x)}
    slugs = {public.repo_slug(_git_out(f, "remote", "get-url", "origin").strip()).lower() for f in folders
             if os.path.isdir(f)}
    return folders, slugs - {""}


def _in_registry(d: str, repo: str, known: tuple[set[str], set[str]]) -> bool:
    """Whether folder ``d`` is in a checkout of a registered repo (or one of its worktrees), or gh's --repo slug
    ``repo`` is one's."""
    if repo:
        return "/".join(repo.lower().split("/")[-2:]) in known[1]   # OWNER/REPO or HOST/OWNER/REPO
    main = paths.main_checkout(d)
    return main is not None and os.path.normcase(os.path.abspath(str(main))) in known[0]


def check_branches(cmds: list[tuple[list[str], str]]) -> str | None:
    """A branch named outside the allowed list (config.json branches.allowed, else BRANCHES) in a repo of the
    registry; None when every new name fits. A name the command does not resolve ($b in a loop) passes."""
    rules = known = None
    for what, name, d, repo in branch_creations(cmds):
        if name in BRANCH_FREE or re.search(r"[$`%(){}]", name):
            continue
        rules = rules or branch_rules()
        if rules[1].fullmatch(name):
            continue
        known = known or registered_repos()
        if not _in_registry(d, repo, known):
            continue
        slug = re.sub(r"[^a-z0-9._-]+", "-", name.lower()).strip("-._") or "x"
        first = next((e for e in rules[0] if e.endswith(("/", "/<slug>")) and e.count("<") <= 1), "")
        hint = f" (such as {first.rpartition('/')[0]}/{slug})" if first else ""
        fix = "rename the branch first (git branch -m NEW), then push it" if what == "gh pr create" else "name it so"
        return (f"{what} refused: the branch name {name} fits none of the allowed names (config.json "
                f"branches.allowed): {', '.join(rules[0])}; a <slug> is lowercase letters, digits, '.', '_' and '-'; "
                f"{fix}{hint}")
    return None


# --- one merger per repo across machines, central mode (wi-brain-ship-lock-repo) ----------------------------------

def _merges_a_pr(words: list[str]) -> str:
    """What merges a pull request in the gh command ``words`` (gh pr merge, gh api PUT on a pull's /merge), ''."""
    from .merger import MERGE_API
    args = words[1:]
    if "--help" in args or "-h" in args:
        return ""
    pos = _first(args, ("-R", "--repo", "--hostname", "-X", "--method", "-f", "-F", "--field", "--raw-field",
                        "-H", "--header", "--input", "-q", "--jq", "-t", "--template", "--cache"))
    if pos[:2] == ["pr", "merge"]:
        return "gh pr merge"
    if pos[:2] == ["api", "graphql"] and any("mergepullrequest" in a.lower() for a in args):
        return "gh api graphql mergePullRequest"
    if pos[:1] != ["api"] or not any(MERGE_API.search(p.lstrip("/")) for p in pos[1:]):
        return ""
    up = [a.upper() for a in args]
    put = any(a in ("-XPUT", "--METHOD=PUT") for a in up) or any(
        a in ("-X", "--METHOD") and i + 1 < len(up) and up[i + 1] == "PUT" for i, a in enumerate(up))
    return "gh api PUT .../pulls/N/merge" if put else ""


def check_merger(cmds: list[tuple[list[str], str]], powershell: bool = False, command: str = "") -> str | None:
    """A pull request merged on a machine that is not config.json ``merge.merger`` (brain.merger, central mode),
    in the call or a command it runs (bash -c, a wrapper: :func:`actions`): refused, naming the ship request that
    hands it to the merger; None everywhere else (no merger named, this machine is it, no merge in the call)."""
    if "gh" not in command.lower() and not any(_prog(words[0]) == "gh" for words, _ in cmds):
        return None   # the cheap test first: the nested reading only for a call that names gh
    run = (words for words, *_ in actions(cmds, "ps" if powershell else "bash", command=command))
    what = next((w for words in run if _prog(words[0]) == "gh" for w in [_merges_a_pr(words)] if w), "")
    if not what:
        return None
    from . import merger
    why = merger.elsewhere()
    return f"{what} refused: {why}" if why else None


# --- one item, one open PR (wi-brain-no-double-work) --------------------------------------------------------------

PULLS_API = lazyre.compile(r"^(?:repos/)?([^/\s]+)/([^/\s]+)/pulls/?$")
GH_FIELDS = ("-f", "-F", "--field", "--raw-field")
GH_VALUES = ("-R", "--repo", "--hostname", "-X", "--method", *GH_FIELDS, "-H", "--header", "--input", "-q", "--jq",
             "-t", "--template", "--cache")


def _field(args: list[str], key: str) -> str | None:
    """The value of ``gh api``'s field ``key`` (-f key=value, -fkey=value, -F, --field, --raw-field, --field=k=v),
    None when none is given."""
    for i, a in enumerate(args):
        flag, eq, rest = a.partition("=")
        val = rest if a.startswith("--") and eq and flag in GH_FIELDS else \
            args[i + 1] if a in GH_FIELDS and i + 1 < len(args) else \
            a[2:] if a[:2] in ("-f", "-F") and len(a) > 2 else None
        if val is not None and val.partition("=")[0] == key:
            return val.partition("=")[2]
    return None


def _gh_opening(args: list[str], d: str):
    """(what, folder, slug, head, base) when the gh arguments ``args`` open a pull request, else None (pr_openings)."""
    if args[:1] == ["pr"] and args[1:2] in (["create"], ["new"]):   # gh pr new: create's alias
        rest = args[2:]
        return ("gh pr create", d, _new_value(rest, ("-R", "--repo")) or "",
                _new_value(rest, ("-H", "--head")) or "", _new_value(rest, ("-B", "--base")))
    pos = _first(args, GH_VALUES)
    if pos[:1] != ["api"]:
        return None
    if pos[1:2] == ["graphql"]:
        made = any("createpullrequest" in a.lower() for a in args)
        return ("gh api graphql createPullRequest", d, "", None, None) if made else None
    return _api_post(args, pos, d)


def _api_post(args: list[str], pos: list[str], d: str):
    """(what, folder, slug, head, base) of gh api's POST on repos/O/R/pulls (a POST named, or implied by its fields
    or by a body, --input), else None (a GET lists them). A body's head is unread: None (refused with claims on)."""
    m = next((hit for p in pos[1:] for hit in [PULLS_API.match(p.lstrip("/"))] if hit), None)
    method = (_new_value(args, ("-X", "--method")) or "").upper()
    body = _new_value(args, ("--input",)) is not None
    fields = body or any(_field(args, k) is not None for k in ("head", "title", "base"))
    if m is None or not (method == "POST" or (not method and fields)):
        return None
    slug = "" if "{" in m.group(1) else f"{m.group(1)}/{m.group(2)}"
    head = _field(args, "head")
    return "gh api POST .../pulls", d, slug, None if body and head is None else head or "", _field(args, "base")


def pr_openings(cmds: list[tuple[list[str], str]], powershell: bool = False, command: str = ""):
    """(what, folder, repo slug or '', head or None, base or None) for each command of the call, or one it runs
    (:func:`actions`), that opens a pull request: gh pr create (-H/--head, -B/--base, -R/--repo), gh api's POST on
    ``repos/O/R/pulls`` (its fields head and base), and gh api graphql's createPullRequest (head and base unread:
    None). --help and -h pass."""
    if "gh" not in command.lower() and not any(_prog(words[0]) == "gh" for words, _ in cmds):
        return
    for words, d, *_ in actions(cmds, "ps" if powershell else "bash", command=command, here=True):
        if _prog(words[0]) == "gh" and "-h" not in words and "--help" not in words:
            hit = _gh_opening(words[1:], d)
            if hit:
                yield hit


def _local_ref(d: str, branch: str, remote_first: bool = False) -> str:
    """The ref of ``branch`` here: its local branch, else origin's (``remote_first``: origin's first, a base as the
    PR will see it); '' when neither exists."""
    refs = [f"refs/heads/{branch}", f"refs/remotes/origin/{branch}"]
    for ref in reversed(refs) if remote_first else refs:
        if _git_out(d, "rev-parse", "--verify", "--quiet", ref).strip():
            return ref
    return ""


def _opening_items(d: str, head: str, base: str | None):
    """(the checkout's top, the head branch, the base branch, {item: fragment} its branch adds) of an opening in
    folder ``d``; None when the branch or the base cannot be read here."""
    from . import sameitem
    top = _git_out(d, "rev-parse", "--show-toplevel").strip()
    head = head.rpartition(":")[2] or _git_out(d, "rev-parse", "--abbrev-ref", "HEAD").strip()
    base = base or _git_out(d, "rev-parse", "--abbrev-ref", "refs/remotes/origin/HEAD").strip().removeprefix(
        "origin/") or "main"
    head_ref = _local_ref(d, head) if head and head != "HEAD" else ""
    base_ref = _local_ref(d, base, remote_first=True)
    if not top or not head_ref or not base_ref:
        return None
    added = sameitem.added_on(Path(top), base_ref, head_ref, timeout=min(10.0, _time_left()))
    return top, head, base, sameitem.items(added)


def check_same_item(cmds: list[tuple[list[str], str]], powershell: bool = False, command: str = "",
                    cfg=None) -> str | None:
    """A pull request opened while another open PR of its repo names an item its branch's changelog fragments name
    (brain.sameitem, wi-brain-no-double-work), with claims on (config.json coordination.claims): refused, naming the
    other PR. Every opening path is read (gh pr create, gh api's POST on .../pulls, in the call or a command it runs);
    gh api graphql's createPullRequest, whose branch the guard does not read, is refused with claims on (gh pr create
    is the door). None when claims are off, the branch adds no fragment naming an item, or the open PRs or the branch
    cannot be read (gh is the call itself: brain merge-ready, which fails closed, still stands before the merge)."""
    opened = list(pr_openings(cmds, powershell, command))
    if not opened:
        return None
    from . import sameitem
    if not sameitem.on((cfg if cfg is not None else config.load()).data):
        return None
    for what, d, slug, head, base in opened:
        if head is None:
            return (f"{what} refused while claims are on: the guard cannot read its branch to check that no other open "
                    "PR builds the same item; open it with gh pr create (wi-brain-no-double-work)")
        try:
            got = _opening_items(d, head, base)
            left = min(sameitem.GH_TIMEOUT, _time_left() - 2.0)
            if got is None:
                raise sameitem.SameItemError(f"{what} in {d}: its branch or base is not in a checkout here")
            if not got[3] or left < 1.0:
                continue
            top, head, base, mine = got
            prs = sameitem.gh_list(slug or public.repo_slug(_git_out(d, "remote", "get-url", "origin").strip()),
                                   Path(top), timeout=left)
        except sameitem.SameItemError as exc:
            _log("merges:same-item", exc)
            continue
        hits = sameitem.clashes(mine, prs, head=head, base=base)
        if hits:
            return f"{what} refused: {sameitem.say(hits, mine)}"
    return None


# --- a merge resolution made against a stale main (wi-brain-merge-stale-main-2) ----------------------------------

def _tag(d: str, ref: str) -> bool:
    """A tag ref, by its full name or a short one no branch shares."""
    if ref.startswith("refs/tags/"):
        return True
    return not ref.startswith("refs/") and bool(_git_out(d, "rev-parse", "--verify", "--quiet", f"refs/tags/{ref}")) \
        and not _git_out(d, "rev-parse", "--verify", "--quiet", f"refs/heads/{ref}")


def _pushed_ref(d: str, remote: str, refspecs: list[str], src: str) -> str:
    """The remote-tracking ref of the branch a push of ``src`` updates (refs/remotes/<remote>/<dest>), '' when the
    remote has no such branch yet. With no refspec naming a destination, git's own answer (``<src>@{push}``: the
    branch's pushRemote or remote, push.default, branch.<b>.merge) when it has one."""
    if not any(":" in spec for spec in refspecs) and not (remote and remote not in _remotes(d)):
        named = remote and remote != _push_remote(d)
        push = "" if named else _git_out(d, "rev-parse", "--symbolic-full-name", f"{src}@{{push}}").strip()
        if push.startswith("refs/remotes/"):
            return push
    dest = src
    for spec in refspecs:
        a, _, b = spec.lstrip("+").partition(":")
        if a == src and b:
            dest = b
    if dest == "HEAD":
        dest = _git_out(d, "rev-parse", "--abbrev-ref", "HEAD").strip()
    dest = dest.removeprefix("refs/heads/")
    ref = f"refs/remotes/{remote}/{dest}"
    return ref if dest and _git_out(d, "rev-parse", "--verify", "--quiet", ref).strip() else ""


def _remotes(d: str) -> set[str]:
    return set(_git_out(d, "remote").split())


def _push_remote(d: str) -> str:
    """The remote a bare git push of the current branch goes to: its pushRemote, else its remote, else origin."""
    branch = _git_out(d, "rev-parse", "--abbrev-ref", "HEAD").strip()
    return _git_out(d, "config", f"branch.{branch}.pushRemote").strip() or \
        _git_out(d, "config", f"branch.{branch}.remote").strip() or "origin"


# What a push's deadline keeps after the stale check's fetch: the check's own reads (0.4 s for a 2.5 MB node file
# on a quiet Linux machine, ten times that on a loaded Windows one) and the checks after it
# (wi-brain-push-guard-merge-timeout). A fetch given less than FETCH_MIN_S is not run: the base is not refreshed and
# the push refused, unless the checkout fetched it moments ago (mergecheck.stale, _fresh).
STALE_RESERVE_S = 8.0
FETCH_MIN_S = 1.0


def _time_left() -> float:
    """Seconds left before this guard run's deadline (the worker's _Clock); infinite outside a hook's run (the MCP
    server, brain commands, tests)."""
    clock = getattr(_local, "clock", None)
    if clock is None:
        return float("inf")
    return clock.start + clock.limit() - time.perf_counter()


def _fetch_budget(most: float) -> float:
    """The seconds a push's stale check gives git fetch: ``most`` (mergecheck.FETCH_TIMEOUT), cut to what the deadline
    leaves past STALE_RESERVE_S; 0 (no fetch) below FETCH_MIN_S. A slow fetch then no longer runs a branch that
    merged main past its deadline, refused again and again."""
    left = min(most, _time_left() - STALE_RESERVE_S)
    return left if left >= FETCH_MIN_S else 0.0


def _pushes_run(cmds: list[tuple[list[str], str]], powershell: bool = False, command: str = ""):
    """_pushes of the call's simple commands and of each one they run (actions: bash -c, a wrapper, a launcher,
    pwsh -Command, a heredoc fed to a shell), ssh's remote commands left out (their push runs on another machine's
    checkout). The cheap test first: a call that never names push holds none."""
    if "push" not in command and not any("push" in w for words, _ in cmds for w in words):
        return
    run = actions(cmds, "ps" if powershell else "bash", command=command, here=True)
    yield from _pushes([(words, d) for words, d, *_ in run])


def check_merge_stale(cmds: list[tuple[list[str], str]], powershell: bool = False, command: str = "") -> str | None:
    """A git push of a branch whose merge of the base (origin's default branch), not on the remote branch yet, lost
    what it merged or what a fresh base holds, or resolved a watched file against a base that has moved since on it
    (brain.mergecheck.stale: it fetches the base again, once per push, within what the deadline leaves, _fetch_budget).
    A tag, a deletion and a branch with no merge of the base pass; so does a repo with no such base. A push the call
    runs through a nested shell or a wrapper (bash -c 'git push', timeout 60 git push) is read too
    (wi-brain-merge-stale-main-3: every path through the door)."""
    for _, d, args in _pushes_run(cmds, powershell, command):
        # imported for a push only: ~0.17 s at rest, ~0.46 s cold, that every other shell call paid (the step
        # merges:stale of the exec events, wi-brain-guard-timing-by-category)
        from . import mergecheck, resume
        remote, refspecs, flags = _push_target(args)
        top = _git_out(d, "rev-parse", "--show-toplevel").strip()
        if not top:
            continue
        remote = remote if remote and not re.search(r"[:/\\]", remote) else _push_remote(d)
        try:
            project = resume.project_for(Path(top))
        except (OSError, ValueError):
            project = None
        project = project if project is not None and getattr(project, "registered", False) else None
        fetched: list[str] = []   # once a ref fetched the base, the push's other refs read it fresh
        for ref, sha in _push_commits(d, refspecs, flags):
            if _tag(d, ref):
                continue
            why = mergecheck.stale(Path(top), sha, project, fetch=not fetched,
                                   pushed=_pushed_ref(d, remote, refspecs, ref), fetched=fetched,
                                   fetch_timeout=_fetch_budget(mergecheck.FETCH_TIMEOUT))
            if why:
                return f"git push refused: {ref} ({sha[:8]}): {why}"
    return None


# --- the hook ----------------------------------------------------------------------------------------------------

# The paths a call takes through the guard, its exec event's category (wi-brain-guard-timing-by-category): guard.sh's
# own runs (prefilter: bash alone, no Python; cannot-run: no Python that imports brain; out-of-time: the Python stopped
# at guard.sh's backstop), then guard.py's by tool, and a
# shell call's by what it runs, the heaviest first: shell:push (the public stamp, the stale merge, the private-text
# advice: git reads of the pushed commits), shell:commit (the secrets, markers and public checks on the staged index),
# shell:git (another git that changes: the production and branch checks), shell:gh, shell (the parse and the tables).
CATEGORIES = ("prefilter", "cannot-run", "out-of-time", "edit", "read", "tool", "remote-control", "archive", "shell",
              "shell:gh", "shell:git", "shell:commit", "shell:push")
SHELL_CATEGORIES = ("shell", "shell:gh", "shell:git", "shell:commit", "shell:push")   # by rank


def shell_category(cmds: list[tuple[list[str], str]]) -> str:
    """The category of a shell call from its simple commands (calls): shell:push for a git push among them, else
    shell:commit for a git commit or a merge|rebase|cherry-pick|revert|am --continue (_continues: its short forms
    too), else shell:git for a git that is not a read (GIT_READS), else shell:gh for gh, else shell."""
    rank = 0
    for words, d in cmds:
        prog = _prog(words[0])
        if prog == "gh":
            rank = max(rank, 1)
            continue
        parts = git_parts(words, d) if prog == "git" else None
        if not parts:
            continue
        sub, args = parts[1], parts[2]
        if sub == "push":
            return SHELL_CATEGORIES[4]
        if sub == "commit" or _continues(sub, args):
            rank = 3
        elif sub not in GIT_READS:
            rank = max(rank, 2)
    return SHELL_CATEGORIES[rank]


def run_category(cmds: list[tuple[list[str], str]], powershell: bool = False, command: str = "") -> str:
    """shell_category, and shell:push for a push nested in a shell or behind a wrapper, whatever runs before it: its
    stale check fetches as any other push's, so it needs a push's deadline."""
    try:
        nested = any(True for _ in _pushes_run(cmds, powershell, command))
    except Exception:  # noqa: BLE001 - a call that cannot be read keeps the category of its own commands
        nested = False
    return SHELL_CATEGORIES[4] if nested else shell_category(cmds)


def protected(cmds: list[tuple[list[str], str]], powershell: bool = False, command: str = "") -> str:
    """What the floor and the owner-only registry protect in a shell call (T29, wi-brain-guard-error-fail-closed), as
    a refusal names it, else '': a push or a commit (shell_category), else a gesture of brain.gestures' registry
    (a strict one under guards.owner_strict only) among its simple commands and those it runs (actions: wrappers,
    launchers, nested shells, ssh). An internal error of the guard, and its deadline, refuse such a call; any other
    goes through, logged. May raise: its caller counts a call it cannot read as protected."""
    cat = shell_category(cmds)
    if cat == "shell:push":
        return "a git push"
    if cat == "shell:commit":
        return "a git commit"
    for words, d, *_ in actions(cmds, "ps" if powershell else "bash", command=command):
        parts = git_parts(words, d) if _prog(words[0]) == "git" else None   # nested: bash -c 'git push', sudo
        if parts and (parts[1] in ("push", "commit") or _continues(parts[1], parts[2])):
            return "a git push" if parts[1] == "push" else "a git commit"
        g = gestures.match(words)
        if g is not None and (g.guard == "always" or gestures.strict()):
            return f"an owner's gesture ({g.name})"
    from . import stampguard
    return stampguard.protected(command)


def _protected_edit(tool: str, inp: dict) -> str:
    """protected for a tool edit: one whose path names a proof of the brain's home (brain.stampguard), else ''."""
    from . import stampguard
    return stampguard.protected(str(inp.get(EDIT_TOOLS[tool]) or ""), edit=True)


UNREAD = "a shell call the guard could not read (it may commit, push or run an owner's gesture)"


def _protected_call(payload: dict) -> str:
    """protected for the call ``payload`` read again from scratch (the outer error path of _judge): a session's
    security settings or the desktop app's scheduled-tasks tool, else a shell call's protected; UNREAD for a shell
    call that cannot be read. Never raises."""
    try:
        tool = str(payload.get("tool_name") or "")
        inp = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
        if RC_TOOL.match(tool) or session_setting(tool, inp):
            return "a session's Remote Control or permission mode"
        if SCHEDULED_TOOL.match(tool):
            return "a scheduled task (the desktop app's tool)"
        if tool in EDIT_TOOLS:
            return _protected_edit(tool, inp)
        if not _is_shell(payload):
            return ""
        command = inp.get("command") or ""
        if not isinstance(command, str):
            return UNREAD
        if not command:
            return ""
        cwd = payload.get("cwd") or os.getcwd()
        if TERMINAL_TOOL.match(tool) and isinstance(inp.get("cwd"), str) and inp["cwd"]:
            cwd = _path(inp["cwd"], cwd)
        powershell = shell_of(tool) == "PowerShell"
        return protected(calls(command, cwd, powershell), powershell, command)
    except Exception as exc:  # noqa: BLE001 - what cannot be read may be a commit: protected
        _log("protected", exc)
        return UNREAD


def _error_refusal(what: str, guard: str = "") -> str:
    """The reason a call ``what`` (protected's) is refused on an internal error of ``guard`` ('' the guard itself)."""
    who = f"the {guard} guard" if guard else "the guard"
    try:
        owner = config.owner_of()
    except Exception:  # noqa: BLE001 - the reason never fails the refusal
        owner = "the owner"
    return (f"{who} failed on {what}, so it refuses (ledger/errors.log, T29): {owner} runs it in their own terminal, "
            "or it is retried once the error is fixed")


def category(payload: dict) -> str:
    """The category guard.py gives the call ``payload`` (a hook's JSON: tool_name, tool_input, cwd), without judging
    it: what brain perf --categories files a killed run under, from the transcript's tool call. The same as the run's
    exec event (tests/test_guard_timing.py checks both)."""
    tool = str(payload.get("tool_name") or "")
    inp = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    if RC_TOOL.match(tool):
        return "remote-control"
    if ARCHIVE_TOOL.match(tool):
        return "archive"
    tool = shell_of(tool)
    from . import tokenguard
    if tool in tokenguard.READ_TOOLS:
        return "read"
    if tool in EDIT_TOOLS:
        return "edit"
    if tool not in SHELL_TOOLS or SCHEDULED_TOOL.match(tool) or session_setting(tool, inp):
        return "tool"
    command = inp.get("command") or ""
    if not isinstance(command, str) or not command:
        return "shell"
    cwd = payload.get("cwd") or os.getcwd()
    if TERMINAL_TOOL.match(str(payload.get("tool_name") or "")) and isinstance(inp.get("cwd"), str) and inp["cwd"]:
        cwd = _path(inp["cwd"], cwd)
    powershell = tool == "PowerShell"
    return run_category(calls(command, cwd, powershell), powershell, command)


def _step(name: str, t0: float) -> None:
    """The time since ``t0`` (time.perf_counter) added to the step ``name`` of the run's exec event (brain.selftime;
    nothing outside a hook's run)."""
    selftime.step(name, time.perf_counter() - t0)


def _tag_category(payload: dict) -> None:
    """The run's category from its payload (category), where refusals returns before its own tag (the floor unreadable
    or not locked); never raises."""
    try:
        _mark(category(payload))
    except Exception:  # noqa: BLE001 - a label never breaks the guard
        pass


def _mark(cat: str) -> None:
    """The run's category, given once the guard knows the path the call takes: its exec event's (brain.selftime.tag)
    and its soft deadline's (the worker's _Clock, which main waits on; the first wins for both)."""
    selftime.tag(cat)
    clock = getattr(_local, "clock", None)
    if clock is not None:
        clock.mark(cat)


def _protect(what: str) -> None:
    """What the call is that its deadline refuses (protected), told to the worker's _Clock before its category."""
    clock = getattr(_local, "clock", None)
    if clock is not None:
        clock.protect(what)


# The soft deadline per category (the module docstring): seconds from guard.sh's first line, under the harness's 30 s
DEADLINES = {"shell": 17.0, "edit": 5.0, "tool": 6.0, "shell:commit": 24.0, "shell:push": 24.0}
DEADLINE_MIN_S = 5.0     # a config.json value below is raised to it: no deadline that the start alone outruns, so
#                          that a short one cannot open every call (brain perf --categories --propose's floor, 5 s)
DEADLINE_MAX_S = 24.0    # 4 s under guard.sh's backstop (BRAIN_GUARD_KILL_S, 28 s; hooks.json's timeout is 30 s): a
#                          decision out of time waits up to 3 s for what it reads (_within), and must be out before it
# What a category does out of time; any other is open. brain perf --categories --propose prints the same
# (brain.hooktiming); config.json guards.deadline_fail only tightens it (FAIL_RANK).
DEADLINE_FAIL = {"shell:commit": "closed", "shell:push": "closed", "remote-control": "closed", "archive": "ask"}
FAIL_RANK = {"open": 0, "ask": 1, "closed": 2}
RECORD_WAIT_S = 1.0      # out of time, the guards ledger's line is waited for this long at most (its lock: 5 s)
READ_WAIT_S = 1.0        # and so is each thing the decision reads: the fail mode, the floor, the owner's name (_within)
OUT_OF_TIME_STEP = "out-of-time"   # the exec event's step of a run past its deadline: that deadline
OUT_OF_TIME = False      # set by main when the deadline passed: guard.py then leaves without waiting for the worker
_local = threading.local()   # the worker thread's _Clock (refusals' tags reach it through _mark) and git answers (_run)


def _family(cat: str) -> str:
    """The category whose deadline and fail mode ``cat`` falls back on: shell for a shell call's, else tool."""
    return "shell" if cat.startswith("shell") else "tool"


def _conf(guards_cfg: dict, key: str) -> dict:
    v = guards_cfg.get(key) if isinstance(guards_cfg, dict) else None
    return v if isinstance(v, dict) else {}


def deadline(cat: str, guards_cfg: dict | None = None) -> float:
    """The soft deadline of the category ``cat`` in seconds: config.json guards.deadlines[cat], else DEADLINES[cat],
    else the same for its family (_family); within DEADLINE_MIN_S and DEADLINE_MAX_S. A value that is not a positive
    number is skipped."""
    conf = _conf(guards_cfg or {}, "deadlines")
    for key in dict.fromkeys((cat, _family(cat))):
        for table in (conf, DEADLINES):
            v = table.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                return float(min(max(v, DEADLINE_MIN_S), DEADLINE_MAX_S))
    return DEADLINES["tool"]


# The deadlines this machine's own run times ask for, derived by brain.hooktiming.remeasure (brain sync and refresh, once
# a day): {"v": 1, "at": ISO time, "since_days", "runs": {category: n}, "deadlines": {category: seconds}}. They only
# lengthen a deadline, within DEADLINE_MAX_S, so a session that wrote the file could not open a call sooner.
MEASURED_V = 1
MEASURED_MAX_AGE_S = 14 * 86400   # an older measure says nothing of the machine now
MEASURED_AHEAD_S = 3600           # nor one dated later than this from now (a clock set back)
MEASURED_MAX_BYTES = 65536


def measured_file() -> Path:
    return paths.brain_home() / "cache" / "guard-deadlines.json"


def measured_deadlines(now: float | None = None) -> dict[str, float]:
    """{category: seconds} of the machine's own measure (measured_file); {} when there is none, or none to trust: not
    a plain file, too large, unreadable, of another ``v``, undated, too old or dated ahead. Never raises."""
    try:
        f = measured_file()
        st = f.stat()
        if not stat.S_ISREG(st.st_mode) or st.st_size > MEASURED_MAX_BYTES:   # a pipe would block the guard
            return {}
        data = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("v") != MEASURED_V or not isinstance(data.get("deadlines"), dict):
            return {}
        at = datetime.fromisoformat(data["at"])
        age = (time.time() if now is None else now) - at.timestamp()
        if at.tzinfo is None or not -MEASURED_AHEAD_S <= age <= MEASURED_MAX_AGE_S:
            return {}
        return {c: float(min(v, DEADLINE_MAX_S)) for c, v in data["deadlines"].items()
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0}
    except Exception:  # noqa: BLE001 - a derived file never breaks the guard: the configured deadlines stand
        return {}


def deadline_now(cat: str, guards_cfg: dict | None = None, measured: dict[str, float] | None = None,
                 started: float = 0.0) -> tuple[float, str]:
    """(the deadline of ``cat`` for this run, its source): the configured one (:func:`deadline`: "config"), the
    machine's own when it is larger ("measured"), DEADLINE_MAX_S when the ``started`` seconds spent before the guard's
    Python ran took more than half of that ("saturated"). Never below the configured one."""
    limit, source = deadline(cat, guards_cfg), "config"
    own = (measured or {}).get(cat, 0.0)
    if own > limit:
        limit, source = own, "measured"
    if started > limit / 2 and limit < DEADLINE_MAX_S:
        limit, source = DEADLINE_MAX_S, "saturated"
    return limit, source


def _is_shell(payload: dict) -> bool:
    return shell_of(str(payload.get("tool_name") or "")) in SHELL_TOOLS


EGRESS_FAIL = {"refuse": "closed", "ask": "ask", "warn": "open"}   # an outbound call out of time: as its mode says
# the programs brain.egress judges in a shell call, read on the command's text before it is parsed (wider on purpose)
EGRESS_SENDERS = lazyre.compile(r"(?i)(?<![\w.-])(?:curl|wget|xh|https?|iwr|irm|invoke-webrequest|invoke-restmethod)"
                                r"(?:\.exe)?(?![\w.-])|(?<![\w.-])gh(?:\.exe)?\s[^|;&]*\bgist\b")


def _egress_fail(tool: str, inp: dict, guards_cfg: dict) -> str:
    """What an outbound call (brain.egress) does out of time under config.json guards.egress.on: its mode's
    (EGRESS_FAIL: refuse fails closed, ask asks, warn passes); open for any other call or with the guard off. A shell
    call counts when its text names a program the guard judges; a git push is shell:push's, closed already. A
    config.json that cannot be read gives no key here: fail_mode closes the call before, its floor being on then."""
    e = guards_cfg.get("egress") if isinstance(guards_cfg, dict) else None
    if not (isinstance(e, dict) and e.get("on") is True):
        return "open"
    from . import egress
    if tool == MONITOR_TOOL and inp.get("ws"):   # the address it opens
        hit = True
    elif shell_of(tool) in SHELL_TOOLS:
        hit = bool(EGRESS_SENDERS.search(str(inp.get("command") or "")))
    else:
        hit = egress.outbound(tool, egress._globs(e.get("local")))
    mode = e.get("mode") if e.get("mode") in EGRESS_FAIL else egress.DEFAULT_MODE
    return EGRESS_FAIL[mode] if hit else "open"


def fail_mode(cat: str | None, payload: dict | None, guards_cfg: dict | None = None, floor_state: str = "off",
              guarded: str = "") -> str:
    """What a call does when its deadline passes: closed (refused), ask (the owner's card) or open (it goes through).
    Closed while the locked floor is on or unknown (``floor_state``, _floor_state: a call the guard could not judge is
    refused, as on its errors; the locked copy's own timer, brain.floorhook, refuses at 18 s), for a call not read yet,
    a session's security settings, the desktop app's scheduled-tasks tool, a shell call not parsed yet (it may be a
    commit) and one the worker found protected (``guarded``: an owner's gesture, as on an internal error, T29); else
    DEADLINE_FAIL's, tightened (never loosened) by config.json guards.deadline_fail for the category or its family."""
    if floor_state != "off" or not isinstance(payload, dict) or guarded:
        return "closed"
    tool = str(payload.get("tool_name") or "")
    inp = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    if RC_TOOL.match(tool) or session_setting(tool, inp) or SCHEDULED_TOOL.match(tool) or (
            tool in EDIT_TOOLS and _protected_edit(tool, inp)):
        return "closed"
    egress_fail = _egress_fail(tool, inp, guards_cfg or {})
    if not cat:
        base = "closed" if _is_shell(payload) else "open"
        return egress_fail if FAIL_RANK[egress_fail] > FAIL_RANK[base] else base
    mode = DEADLINE_FAIL.get(cat, "open")
    if FAIL_RANK[egress_fail] > FAIL_RANK[mode]:
        mode = egress_fail
    conf = _conf(guards_cfg or {}, "deadline_fail")
    for key in dict.fromkeys((cat, _family(cat))):
        v = conf.get(key)
        if isinstance(v, str) and FAIL_RANK.get(v, -1) > FAIL_RANK[mode]:
            mode = v
    return mode


class _Clock:
    """One guard run's soft deadline: when it started (guard.sh's first line, else now), the payload and category
    its worker found, the worker's output and whether it is done. main waits on it (wait); the worker tells it
    (publish, mark, run's end)."""

    def __init__(self, guards_cfg: dict):
        # counted on perf_counter, monotonic and fine-grained: time.time() moves by 15.6 ms steps on Windows before
        # Python 3.13 (a 2 s deadline given up 87 µs early, wi-brain-windows-ci-flakes) and with the wall clock;
        # guard.sh's start (epoch seconds) is brought onto it once
        now = time.perf_counter()
        t0 = selftime.hook_t0()
        self.started = max(0.0, time.time() - t0) if t0 is not None else 0.0   # bash, the interpreter, the imports
        self.start = now - self.started
        self.conf = guards_cfg
        self.measured = measured_deadlines()   # the machine's own, read once per run
        self.payload: dict | None = None
        self.category: str | None = None
        self.refused: str | None = None   # the refusal the worker found, set before its ledger write
        self.protected = ""   # what the call is that its deadline refuses (protected), set before its category
        self.done = False
        self.out = io.StringIO()
        self._cond = threading.Condition()

    def run(self, stdin) -> None:
        _local.clock = self
        _local.asked = {}   # git rev-parse's answers (_run): this thread judges one call, then ends
        try:
            _judge(stdin, self.out)
        finally:
            with self._cond:
                self.done = True
                self._cond.notify_all()

    def publish(self, payload: dict) -> None:
        """The call read; a call that is not a shell call has its category from its tool alone."""
        try:
            cat = None if _is_shell(payload) else category(payload)
        except Exception:  # noqa: BLE001 - a label never breaks the guard (fail_mode reads the tool again)
            cat = None
        with self._cond:
            self.payload = payload
            self.category = self.category or cat
            self._cond.notify_all()

    def protect(self, what: str) -> None:
        with self._cond:
            self.protected = self.protected or what

    def mark(self, cat: str) -> None:
        with self._cond:
            if not self.category and cat:
                self.category = cat
                self._cond.notify_all()

    def limit(self) -> float:
        """The deadline as known now, in seconds (:meth:`limit_source`)."""
        return self.limit_source()[0]

    def limit_source(self) -> tuple[float, str]:
        """(The deadline as known now, its source, :func:`deadline_now`): the category's; a shell call not parsed yet,
        the longest of the shell's; a call not read yet, DEADLINE_MAX_S."""
        cats = (self.category,) if self.category else SHELL_CATEGORIES \
            if self.payload is not None and _is_shell(self.payload) else ()
        return max((deadline_now(c, self.conf, self.measured, self.started) for c in cats), key=lambda x: x[0],
                   default=(DEADLINE_MAX_S, "config"))

    def wait(self) -> bool:
        """Whether the worker finished within the deadline (re-read each time the worker says more)."""
        with self._cond:
            while not self.done:
                left = self.start + self.limit() - time.perf_counter()
                if left <= 0:
                    return False
                self._cond.wait(left)
            return True


def _out_of_time(clock: _Clock, cfg, stdout) -> int:
    """The decision of a call whose deadline passed, by its fail mode: a refusal, the owner's card or nothing (the call
    goes through); then the guards ledger's line (waited RECORD_WAIT_S at most) and the exec event's step. An error
    on the way refuses the call."""
    global OUT_OF_TIME
    OUT_OF_TIME = True
    try:
        return _decide_out_of_time(clock, cfg, stdout)
    except Exception as exc:  # noqa: BLE001 - out of time and unable to say why: refused, never let through
        _log("deadline", exc)
        return _emit(stdout, "deny", "brain guard: out of time, retry: the guard ran out of its deadline and could not "
                                     "decide how to fail (ledger/errors.log), so it refuses.")


def _within(read, late: str) -> str:
    """``read()``, waited READ_WAIT_S at most: ``late`` past it, or on an error. The decision out of time is written
    before guard.sh's backstop whatever a read meets (a disk that hangs, an import the worker holds)."""
    got: list[str] = []

    def run() -> None:
        try:
            got.append(read())
        except Exception as exc:  # noqa: BLE001 - said in the log; ``late`` stands
            _log("deadline", exc)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(READ_WAIT_S)
    return got[0] if got else late


def _decide_out_of_time(clock: _Clock, cfg, stdout) -> int:
    with clock._cond:
        cat, payload, (limit, source), refused = clock.category, clock.payload, clock.limit_source(), clock.refused
        guarded = clock.protected
    written = clock.out.getvalue()
    if written.endswith("\n"):   # the worker had answered, its ledger write or notes still running: its answer
        (stdout or sys.stdout).write(written)
        return 0
    if refused:   # the worker had found a refusal and was writing it to the ledger: refused, as it decided
        plugin = config.claude(cfg)["plugin"] if cfg is not None else "brain"
        return _emit(stdout, "deny", f"{plugin} guard: {refused}.")
    # the floor is read only for a call it would close: one already closed is refused without waiting for it
    mode, floor_state = _within(lambda: fail_mode(cat, payload, clock.conf, guarded=guarded), "closed"), "off"
    if mode != "closed":
        floor_state = _within(_floor_state, "unknown")
        mode = mode if floor_state == "off" else "closed"
    try:
        plugin = config.claude(cfg)["plugin"]
    except Exception:  # noqa: BLE001
        plugin = "brain"
    what = cat or ("shell" if isinstance(payload, dict) and _is_shell(payload) else "unread")
    whence = {"measured": "measured from this machine's own run times: brain perf --categories",
              "saturated": f"the longest: the machine is saturated, the guard's start alone took {clock.started:.1f} s",
              }.get(source, "config.json guards.deadlines")
    took = f"its checks of this {what} call took more than its {limit:g} s deadline ({whence})"
    if mode == "closed":
        why = ("and while the locked floor is on (or config.json cannot be read) no call is let through unchecked"
               if floor_state != "off"
               else f"and {guarded} is not let through unchecked" if guarded
               else f"and a {what} call is not let through unchecked")
        reason = (f"{plugin} guard: out of time, retry: {took}, {why}. Retry it: the next run is usually faster "
                  "(brain perf --categories shows the slow runs).")
        _emit(stdout, "deny", reason)
    elif mode == "ask":
        owner = _within(lambda: config.owner(cfg), "the owner")
        reason = f"{plugin} guard: out of time: {took}, so the call is left to {owner}'s approval."
        _emit(stdout, "ask", reason)
    else:
        reason = f"{plugin} guard: out of time: {took}; the call goes through unchecked, as a harness kill would."
    try:
        (stdout or sys.stdout).flush()
    except Exception:  # noqa: BLE001
        pass
    selftime.step(OUT_OF_TIME_STEP, limit)
    if isinstance(payload, dict):
        rec = threading.Thread(target=_record_quietly, args=(payload, "deadline", what,
                                                              {"closed": "denied", "ask": "asked"}.get(mode, "passed"),
                                                              reason), daemon=True)
        rec.start()
        rec.join(RECORD_WAIT_S)
    return 0


def _record_quietly(payload: dict, guard: str, check: str, decision: str, reason: str) -> None:
    try:
        _record(payload, guard, check, decision, reason)
    except Exception as exc:  # noqa: BLE001
        _log(guard, exc)


def refusals(payload: dict, strict: bool = False):
    """(guard, check, reason, request) for each check that refuses the call, in order, lazily; ``check`` tells a
    guard's refusals apart in the ledger (the production guard's edit, git and shell-write; the owner guard's category;
    the power guard's machine, node, wake, cluster and bot); ``request`` is the action put to the owner (owner and
    power), else None. ``strict`` (the MCP server, brain.mcpguards): a check that raises refuses the call instead of
    letting the others judge it alone; a hook stays fail-open."""
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input") or {}
    cwd = payload.get("cwd") or os.getcwd()
    if TERMINAL_TOOL.match(tool):
        cwd = _path(inp["cwd"], cwd) if isinstance(inp.get("cwd"), str) and inp["cwd"] else cwd
    tool = shell_of(tool)
    from . import tokenguard   # the machine's IPC token (wi-brain-ipc-token-read-guard); it imports this module
    if tool in tokenguard.READ_TOOLS:   # Read and Grep: the token check alone, before the floor (which never sees them)
        _mark("read")
        yield from _token(lambda: tokenguard.check(tool, inp, cwd), strict)   # on under its key, the MCP server's too
        return
    t = time.perf_counter()
    try:
        cfg = config.load()   # read once per call: the floor's settings and the file that sets them
        anchor = config.anchored(cfg)   # the config.json found without BRAIN_CONFIG, when it names another
        lock = floor.read_lock()   # the machine's lock (brain floor lock), out of a session's reach once applied
        fl = floor.effective(cfg, lock, anchor)   # config.json's floor, its anchor's and the lock file's: any says on
        unlocked = floor.unlocked(cfg, fl, lock)   # the paths the lock holds checked once per call
        _step("config", t)
    except Exception as exc:   # the floor cannot be known (brain_home refused, say): the guard fails closed
        _log("floor", exc)
        _tag_category(payload)   # before the yield: main stops at the first refusal
        yield ("floor", "error", f"the guard could not read config.json, which says whether the locked floor is on "
                                 f"({type(exc).__name__}), so it refuses", None)
        return
    if unlocked:   # floor only, or a lock that no longer holds: the session could rewrite what the guard reads
        _tag_category(payload)
        yield ("floor", "lock", f"the floor is not locked: {unlocked}; every call is refused until "
                                f"{config.owner_of()} runs brain floor lock (its plan prints the elevated command)",
               None)
        return
    strict = strict or fl["refuse"] or fl["only"]   # the floor on: a check that cannot judge the call refuses it
    only = fl["only"]     # floor only: the floor's refusals, the secrets check and the override protection
    if strict and (fl["refuse"] or fl["only"]):
        from . import floorguard   # here, the floor on only: it imports this module, and the floor off never pays it
    else:
        floorguard = None
    if tool in EDIT_TOOLS:
        _mark("edit")
        t = time.perf_counter()
        reason = None if only else check_production(tool, inp, [], cwd)
        _step("production:edit", t)
        if reason:
            yield "production", "edit", reason, None
        t = time.perf_counter()
        hit = check_owner(tool, inp, [], cwd)
        _step("owner", t)
        if hit and (not only or hit[0] == "override"):
            yield "owner", *hit
        t = time.perf_counter()
        reason = floorguard.check_files(tool, inp, [], cwd, fl, cfg.file, anchor_file=anchor and anchor.file) \
            if floorguard else None
        _step("floor:config", t)
        if reason:
            yield "floor", "config", reason, None
        t = time.perf_counter()
        yield from _proofs(tool, inp, cwd, strict)
        _step("owner:proofs", t)
        yield from _token(lambda: tokenguard.check(tool, inp, cwd), strict)   # under its key, whatever the floor
        return
    if SCHEDULED_TOOL.match(tool) or session_setting(tool, inp):
        _mark("tool")
        t = time.perf_counter()
        hit = check_owner(tool, inp, [], cwd)
        _step("owner", t)
        if hit:
            yield "owner", *hit
        return
    if tool not in SHELL_TOOLS:   # an outbound tool call (WebFetch, WebSearch, an MCP tool): the egress guard alone
        _mark("tool")
        if not only:
            from . import egress
            t = time.perf_counter()
            yield from _egress(lambda: egress.check_tool(tool, inp, cwd, cfg), payload, strict)
            _step("egress", t)
        return
    command = inp.get("command") or ""
    if not command:
        _mark("shell")
        if payload.get("tool_name") == MONITOR_TOOL and inp.get("ws") and not only:   # the address it opens leaves
            from . import egress
            yield from _egress(lambda: egress.check_tool(MONITOR_TOOL, inp, cwd, cfg), payload, strict)
        return
    powershell = tool == "PowerShell"
    t = time.perf_counter()
    cmds = calls(command, cwd, powershell)
    _step("parse", t)
    try:   # what an internal error, and the deadline, refuse (T29): told to the clock before the category
        guarded = protected(cmds, powershell, command)
    except Exception as exc:  # noqa: BLE001 - a call the guard cannot classify may be a commit
        _log("protected", exc)
        guarded = UNREAD
    _protect(guarded)
    _mark(run_category(cmds, powershell, command))
    shell = "ps" if powershell else "bash"
    from . import stampguard   # the proofs of the brain's home; it imports this module
    floor_checks = (("floor", "config", lambda: floorguard.check_files(tool, inp, cmds, cwd, fl, cfg.file, command,
                                                                        anchor and anchor.file)),
                    ("floor", None, lambda: floorguard.check_floor(cmds, fl, command, shell))) if floorguard else ()
    checks = ((("owner", "override", lambda: check_override(cmds, powershell, command)),
               ("owner", tokenguard.CHECK, lambda: tokenguard.check(tool, inp, cwd, cmds, command, powershell)),
               ("public", "config", lambda: check_config(cmds)), ("secrets", "secrets", lambda: check_secrets(cmds)))
              if only else
              (("production", "git", lambda: check_production(tool, inp, cmds, cwd)),
               ("production", "shell-write", lambda: check_shell_writes(cmds, powershell)),
               ("owner", None, lambda: check_owner(tool, inp, cmds, cwd, powershell, command)),
               ("owner", tokenguard.CHECK, lambda: tokenguard.check(tool, inp, cwd, cmds, command, powershell)),
               ("power", None, lambda: check_power(cmds, powershell, command)),
               ("search", "root", lambda: check_search(cmds, powershell, command)),
               ("third-party", None, lambda: check_third_party(cmds, cwd, powershell, command)),
               ("attribution", "attribution", lambda: check_attribution(command, cmds)),
               ("public", "config", lambda: check_config(cmds)),
               ("secrets", "secrets", lambda: check_secrets(cmds)),
               ("markers", "markers", lambda: check_markers(cmds)),
               ("generated", "views", lambda: check_generated(cmds, cfg)),
               ("public", "public", lambda: check_public(cmds)),
               ("public", "commit", lambda: check_public_commit(cmds)),
               ("public", "message", lambda: check_public_text(cmds, powershell, command, cwd)),
               ("public", "boundary", lambda: check_boundary(cmds)),
               ("branches", "name", lambda: check_branches(cmds)),
               ("merges", "stale", lambda: check_merge_stale(cmds, powershell, command)),
               ("merges", "merger", lambda: check_merger(cmds, powershell, command)),
               ("merges", "same-item", lambda: check_same_item(cmds, powershell, command, cfg)),
               ("egress", None, lambda: _egress_shell(cmds, powershell, command, cfg))))
    # the proofs of the brain's home, after the floor, whose own words say more of what both refuse
    proofs = (("owner", "override", lambda: stampguard.check(tool, inp, cwd, cmds, command, powershell)),)
    for guard, check, run in (*checks, *floor_checks, *proofs):
        t = time.perf_counter()
        try:
            out = run()
        except Exception as exc:  # one check's error lets the others run (and goes to ledger/errors.log)
            _step(f"{guard}:{check}" if check else guard, t)
            _log(guard, exc)
            if strict:   # the MCP server (brain.mcpguards): a check that cannot judge the call refuses it
                yield guard, check or "error", f"the {guard} guard could not judge the call ({type(exc).__name__})", None
            elif guarded:   # a commit, a push or an owner's gesture (T29): refused, the guard's override lifts it
                yield guard, "error", _error_refusal(f"{guarded} ({type(exc).__name__})", guard), None
            else:   # any other call goes on, its error logged (errors.log, and the guards ledger when it exists)
                _record_quietly(payload, guard, "error", "passed", f"the {guard} guard failed "
                                                                   f"({type(exc).__name__}); the call is not protected")
            continue
        _step(f"{guard}:{check}" if check else guard, t)
        if isinstance(out, str):
            yield guard, check, out, None
        elif out:
            yield guard, *out


def _egress_shell(cmds, powershell: bool, command: str, cfg):
    """The egress guard's shell check (brain.egress), imported only when config.json turns it on, or cannot be read
    (what the guard would have stopped is then refused)."""
    g = cfg.get("guards") if cfg is not None else None
    e = g.get("egress") if isinstance(g, dict) else None
    if not (isinstance(e, dict) and e.get("on") is True) and not getattr(cfg, "error", ""):
        return None
    from . import egress
    return egress.check_shell(cmds, powershell, command, cfg)


def _egress(run, payload: dict, strict: bool):
    """The egress guard (brain.egress) on an outbound tool call: its (guard, check, reason, None), else nothing. An
    error lets the call through, logged (errors.log and the guards ledger), but under ``strict``."""
    try:
        hit = run()
    except Exception as exc:
        _log("egress", exc)
        if strict:
            yield "egress", "error", f"the egress guard could not judge the call ({type(exc).__name__})", None
        else:
            _record_quietly(payload, "egress", "error", "passed",
                            f"the egress guard failed ({type(exc).__name__}); the call is not protected")
        return
    if hit:
        yield "egress", *hit


def _egress_soft(check: str, reason: str) -> tuple[str, str, str] | None:
    """(check, reason, mode) of an egress finding under the modes ask and warn (brain.egress), None under refuse (the
    mode of a config.json that cannot be read) or for the guard's own error (which refuses only under strict)."""
    from . import egress
    how = egress.settings()["mode"]
    return (check, reason, how) if check != "error" and how != "refuse" else None


def _egress_ask(payload: dict, stdout, hit: tuple[str, str, str]) -> int:
    """The owner's card for an egress finding, logged asked; a card the ledger cannot take is still a card."""
    try:
        _record(payload, "egress", hit[0], "asked", hit[1])
    except Exception as exc:
        _log("egress", exc)
    plugin = config.claude(config.load())["plugin"]
    return _emit(stdout, "ask", f"{plugin} guard: {hit[1]}. {config.owner_of()} confirms the call or refuses it")


def _egress_warning(payload: dict, hit) -> list[str]:
    """The session's note for an egress finding under warn, logged warned; [] for none."""
    if hit is None:
        return []
    _record(payload, "egress", hit[0], "warned", hit[1])
    return [f"Egress warning: {hit[1]}."]


def _proofs(tool: str, inp: dict, cwd: str, strict: bool):
    """The owner guard's check on the proofs of the brain's home (brain.stampguard) on a tool edit: its refusal, else
    nothing; an error refuses an edit whose path names one, and any edit under ``strict``."""
    from . import stampguard
    try:
        hit = stampguard.check(tool, inp, cwd)
    except Exception as exc:
        _log("owner", exc)
        if strict or _protected_edit(tool, inp):
            yield "owner", "override", f"the owner guard could not judge the call ({type(exc).__name__})", None
        return
    if hit:
        yield "owner", *hit


def _token(run, strict: bool):
    """The owner guard's check token (brain.tokenguard) on a tool call: its refusal, else nothing; an error lets the
    call through but under ``strict``, as the shell checks."""
    from . import tokenguard
    try:
        reason = run()
    except Exception as exc:
        _log("owner", exc)
        if strict:
            yield "owner", tokenguard.CHECK, f"the owner guard could not judge the call ({type(exc).__name__})", None
        return
    if reason:
        yield "owner", tokenguard.CHECK, reason, None


def check_override(cmds, powershell: bool = False, command: str = ""):
    """(category, reason, None) for a shell call that lifts a guard for later sessions: check_owner's override
    category alone (the guards' override set in the environment, Claude Code's settings or a shell profile; a gesture
    of category override, brain usage allow or brain handover root; a write into the usage allow file, the chain
    roots or the desktop app's session files and their index, app_files). A floor-only machine runs it so that a session cannot lift its own floor (wi-brain-unadopted-floor)."""
    if not cmds:
        return None
    sub = "ps" if powershell else "bash"
    what = _override(command, cmds, sub)
    if what:
        return ("override", f"{what} refused: the guards' override is {config.owner_of()}'s, set in Claude Code's "
                            "environment", None)
    for words, _, sh, _ in actions(cmds, sub, command=command):
        g = gestures.match(words)
        if g is not None and g.category == "override" and (g.guard != "strict" or gestures.strict()):
            remote = " over ssh" if sh == "ssh" else ""
            return ("override", f"{g.name}{remote} refused: {g.why}; it is {config.owner_of()}'s, in their own "
                                "terminal (brain.gestures)", None)
    what = _usage_override(cmds, sub)
    if what:
        return ("override", f"{what} refused: it lifts the usage guard (brain.governor), which is "
                            f"{config.owner_of()}'s to do in their own terminal", None)
    what = _root_override(cmds, sub)
    if what:
        return ("override", f"{what} refused: it marks a coordinators' chain root, which lets a session switch "
                            f"Remote Control; that mark is {config.owner_of()}'s, in their own terminal", None)
    what = _app_override(cmds, sub)
    if what:
        return ("override", f"{what} refused: the desktop app writes its session files, which the guards read to let "
                            f"Remote Control and archive_session through; a session writes none", None)
    return None   # the push-back's switch lifts no guard: check_owner's alone, like its command (category profile)


def floor_settings(cfg) -> dict:
    """The floor the guard holds (brain.floor.effective): config.json's, its anchor's (brain.config.anchored) and the
    machine's lock file's."""
    return floor.effective(cfg, floor.read_lock(), config.anchored(cfg))


def _floor_state() -> str:
    """'on' (config.json floor.refuse or floor.only), 'off', or 'unknown' when config.json cannot be read: the
    guard's errors fail closed unless it is 'off'."""
    try:
        fl = floor_settings(config.load())
    except Exception:
        return "unknown"
    return "on" if fl["refuse"] or fl["only"] else "off"


def terminal_shell() -> str:
    """The shell tool a Terminal panel command is judged as: PowerShell on Windows, else Bash."""
    return "PowerShell" if os.name == "nt" else "Bash"


def shell_of(tool: str) -> str:
    """The shell tool the call of ``tool`` is judged as: a Terminal panel command as terminal_shell says, the Monitor
    tool's as Bash; any other tool, itself."""
    if tool == MONITOR_TOOL:
        return "Bash"
    return terminal_shell() if TERMINAL_TOOL.match(tool) else tool


def _log(guard: str, exc: Exception) -> None:
    try:
        from .capture import _log_error
        _log_error(f"guard {guard}", exc)
    except Exception:
        pass


def allowed() -> set[str]:
    """The guards the override lifts: names (production, owner...), guard:check pairs (owner:installer, power:cluster),
    or all. Wherever a lock file exists the floor's are dropped: brain floor unlock, elevated, alone lifts a locked
    floor (the environment is the session's)."""
    raw = os.environ.get(ALLOW_ENV, "")
    names = {w.strip().lower() for w in raw.split(",") if w.strip()}
    names = set(GUARDS) | names if "all" in names else names
    if names and floor.read_lock() is not None:
        names = {n for n in names if n != "floor" and not n.startswith("floor:")}
    return names


def _record(payload: dict, guard: str, check: str, decision: str, reason: str, request: dict | None = None,
            case: str | None = None, level: str | None = None) -> bool:
    """Append the refusal, override or exception (``case``) to the guards ledger; True when written. A request for
    the owner, or an exception, creates the ledger folder: brain queue add --guard reads it there."""
    d = paths.ledger_dir()
    if os.environ.get("BRAIN_CAPTURE", "1") == "0":
        return False
    if request is not None or case is not None:
        d.mkdir(parents=True, exist_ok=True)
    if not d.is_dir():
        return False
    at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rec = {"at": at, "event": "guard", "guard": guard, "check": check, "decision": decision, "reason": reason,
           "tool": payload.get("tool_name"), "session_id": payload.get("session_id"),
           "tool_use_id": payload.get("tool_use_id"), "cwd": payload.get("cwd")}
    if request is not None:
        rec["request"] = request
    if case is not None:
        rec["case"] = case
        rec["what"] = {k: v for k, v in (payload.get("tool_input") or {}).items() if not str(k).startswith("_")}
    if level is not None:   # the gesture's automation level the decision read (brain.automation.enforce)
        rec["level"] = level
    t = time.perf_counter()
    timing.append(d / f"guards-{at[:7]}.jsonl", rec)  # under the ledger's lock: every session's hook writes here
    _step("record", t)   # the lock's wait counted: every session's hook writes there
    return True


def queue_hint(request: dict, recorded: bool, tool: str) -> str:
    """How the agent puts the refused action in the owner's queue (config.owner_of): by its ledger ref, else with the
    exact command."""
    owner = config.owner_of()
    if recorded:
        return (f"; put it in {owner}'s queue with the exact command: brain queue add --kind action --guard "
                f"{request['ref']} [--item ID]")
    words = ["brain", "queue", "add", "--kind", "action", "--title", request_title(request), "--what",
             request["command"] or request["what"]]
    hint = _quote(words, "powershell" if tool == "PowerShell" else "bash")
    return f"; put it in {owner}'s queue: " + " ".join(hint.split("\n"))


def request_title(request: dict) -> str:
    """The title of the action a refusal puts in the queue: the power guard's check, else the owner's category."""
    label = {"machine": "Power", "node": "Cluster node", "wake": "Wake-on-LAN", "cluster": "Cluster",
             "bot": "The /power bot", "download": "Third-party script",
             "plugin": "Third-party plugin", "skills": "Third-party skill"}.get(request["category"]) or \
        f"{config.owner_of()}'s alone ({request['category']})"
    title = f"{label}: {request['what']}"
    return title if len(title) <= 100 else title[:99] + "…"


def main(stdin=None, stdout=None) -> int:
    """The PreToolUse hook: the call on ``stdin`` judged (_judge) in a worker thread within its soft deadline (the
    module docstring); its output, or out of time the category's fail mode (_out_of_time), on ``stdout``. Never
    raises; 0."""
    global OUT_OF_TIME
    OUT_OF_TIME = False
    try:
        cfg = config.load()   # the deadlines; an unreadable config.json leaves the defaults (the worker judges it)
        guards_cfg = cfg.get("guards") or {}
    except Exception:  # noqa: BLE001
        cfg, guards_cfg = None, {}
    clock = _Clock(guards_cfg if isinstance(guards_cfg, dict) else {})
    try:
        threading.Thread(target=clock.run, args=(stdin,), name="brain-guard", daemon=True).start()
    except Exception:  # noqa: BLE001 - no thread to be had: judged here, unbounded, as before
        return _judge(stdin, stdout)
    if clock.wait():
        (stdout or sys.stdout).write(clock.out.getvalue())
        return 0
    return _out_of_time(clock, cfg, stdout)


def _judge(stdin=None, stdout=None) -> int:
    """The call judged: its refusal, card or notes on ``stdout`` (main's worker buffer). Never raises."""
    payload = None
    try:
        payload = midsession.read_payload(stdin)   # UTF-8 bytes, whatever the console's codepage
        clock = getattr(_local, "clock", None)
        if clock is not None:
            clock.publish(payload)
        ok = allowed()
        mode = payload.get("permission_mode")
        rc_why, case, rc_level = "", None, None
        if RC_TOOL.match(str(payload.get("tool_name") or "")):
            _mark("remote-control")
            try:
                t = time.perf_counter()
                case, rc_why = remote_control(payload)
                _step("remote-control", t)
                if case:   # one of the three exceptions: its gesture's level says who confirms (brain.automation)
                    rc_level = automation.enforce(RC_GESTURES[case], True, mode)
                    if rc_level.decision == "deny":
                        reason = f"set_remote_control {rc_why}, but {rc_level.why}"
                        _record(payload, "owner", "security-settings", "denied", reason, case=case,
                                level=rc_level.level)
                        return _emit(stdout, "deny", _level_refusal(reason))
                # every decision is logged: a pass the ledger did not take is no pass
                if case and not _record(payload, "owner", "security-settings", LOGGED[rc_level.decision], rc_why,
                                        case=case, level=rc_level.level):
                    case, rc_why, rc_level = None, "the pass could not be logged in the guards ledger", None
            except Exception as exc:   # an error is no exception: the call goes on to its refusal
                _log("owner", exc)
                case, rc_why, rc_level = None, "the session tree or the ledger could not be read", None
        is_archive, archive_case, archive_why = ARCHIVE_TOOL.match(str(payload.get("tool_name") or "")), None, ""
        arc_level = None
        if is_archive and archive_waits_on():
            try:
                t = time.perf_counter()
                waits = archive_waits(payload)
                _step("archive-waits", t)
            except Exception as exc:   # an error is no refusal: the archive case below still bounds the call
                _log("owner", exc)
                waits = ""
            if waits and ("owner" in ok or f"owner:{WAITS_CHECK}" in ok):
                _record(payload, "owner", WAITS_CHECK, "overridden", waits, case="waits")
            elif waits:
                reason = f"{config.claude(config.load())['plugin']} guard: archive_session refused: {waits}."
                clock = getattr(_local, "clock", None)
                if clock is not None:   # decided: a deadline passing during the ledger's write still refuses
                    clock.refused = f"archive_session refused: {waits}"
                try:   # a refusal the ledger does not take is still a refusal
                    _record(payload, "owner", WAITS_CHECK, "denied", waits, case="waits")
                except Exception as exc:  # noqa: BLE001
                    _log("owner", exc)
                return _emit(stdout, "deny", reason)
        if is_archive and (gated := _leftovers_gate(payload, ok, stdout)) is not None:
            return gated
        if is_archive:
            _mark("archive")
            try:
                t = time.perf_counter()
                archive_case, archive_why = archive(payload)
                _step("archive", t)
            except Exception as exc:   # an error is no pass: outside the conditions
                _log("owner", exc)
                archive_case, archive_why = None, "the session tree, the session's work or the ledger could not be read"
            arc_level = automation.enforce("session-archive", bool(archive_case), mode)   # never raises
            if arc_level.decision == "deny":
                reason = f"archive_session refused: {archive_why}; {arc_level.why}"
                try:   # a refusal the ledger does not take is still a refusal (as set_remote_control's)
                    _record(payload, "owner", "session-archive", "denied", reason, case=archive_case or "outside",
                            level=arc_level.level)
                except Exception as exc:
                    _log("owner", exc)
                return _emit(stdout, "deny", _level_refusal(reason))
            if archive_case and not _record(payload, "owner", "session-archive", LOGGED[arc_level.decision],
                                            archive_why, case=archive_case, level=arc_level.level):
                archive_case, archive_why = None, "the pass could not be logged in the guards ledger"
                arc_level = automation.enforce("session-archive", False, mode)
                if arc_level.decision == "deny":
                    return _emit(stdout, "deny", _level_refusal(f"archive_session refused: {archive_why}; "
                                                                f"{arc_level.why}"))
        egress_hit = None   # the egress guard's finding under its modes ask and warn (brain.egress)
        for guard, check, reason, request in refusals(payload):
            if case and check == "security-settings":   # one of the three exceptions, logged above
                continue
            if (guard in ok or f"{guard}:{check}" in ok) and check not in UNLIFTED:
                _record(payload, guard, check, "overridden", reason, request)
                continue
            if guard == "egress" and egress_hit is None and (soft := _egress_soft(check, reason)):
                egress_hit = soft   # ask and warn wait for the other guards: any refusal of theirs comes first
                continue
            if rc_why and check == "security-settings":
                reason += f" (none of the three exceptions: {rc_why})"
            clock = getattr(_local, "clock", None)
            if clock is not None:   # decided: a deadline passing during the ledger's write (its lock) still refuses
                clock.refused = reason
            try:   # a refusal the ledger or config.json cannot take is still a refusal (T29)
                recorded = _record(payload, guard, check, "denied", reason, request)
            except Exception as exc:  # noqa: BLE001
                _log(guard, exc)
                recorded = False
            if request is not None:
                tool = payload.get("tool_name") or ""
                reason += queue_hint(request, recorded, shell_of(tool))
            try:
                cfg = config.load()
                reason = f"{config.claude(cfg)['plugin']} guard: {reason}. " + (
                    f"No override: {check} is {config.owner(cfg)}'s alone, in the app." if check in UNLIFTED else
                    f"No override: the floor is locked; {config.owner(cfg)} lowers it with brain floor lock --lower "
                    "or removes it with brain floor unlock (both elevated, their plans print the command)."
                    if guard == "floor" and floor.read_lock() is not None else
                    f"Override ({config.owner(cfg)} only): {ALLOW_ENV}={guard} (or {guard}:{check}) in Claude "
                    "Code's environment.")
            except Exception as exc:  # noqa: BLE001
                _log(guard, exc)
                reason = f"brain guard: {reason}."
            reason = " ".join(reason.splitlines())   # one line: a tool's path may end with a newline it quotes
            (stdout or sys.stdout).write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}) + "\n")
            return 0
        if egress_hit is not None and egress_hit[2] == "ask":   # the owner's card: no other guard refused the call
            return _egress_ask(payload, stdout, egress_hit)
        if is_archive and not archive_case:
            _record(payload, "owner", "session-archive", "asked", archive_why, case="outside",
                    level=arc_level.level if arc_level else None)   # logged too
            (stdout or sys.stdout).write(json.dumps(archive_ask(archive_why)) + "\n")
            return 0
        # its conditions held (logged above): auto allows it, no card whatever the mode; ask asks, the card, whatever
        # the tool's native rule (an allow of the other gesture's level, or of a level lowered since the render)
        held = next(((tool, x) for tool, x in (("set_remote_control", rc_level if case else None),
                                               ("archive_session", arc_level if archive_case else None))
                     if x is not None and x.decision in LOGGED), None)
        if held is not None:
            return _emit(stdout, held[1].decision,
                         f"{config.claude(config.load())['plugin']} guard: {held[0]}: {held[1].why}")
        notes = _egress_warning(payload, egress_hit)   # warn: the call goes on, the session told
        t = time.perf_counter()
        note = heredoc_note(payload)
        _step("notes", t)   # the notes' own time; a warning's ledger write is the step record
        if note:
            _record(payload, "heredoc", "backslash", "warned", note)
            notes.append(note)
        t = time.perf_counter()
        try:
            note = private_text_note(payload)
        except Exception as exc:   # advice that fails is no advice: the push goes on (ledger/errors.log)
            _log("public", exc)
            note = None
        _step("notes", t)
        if note:
            _record(payload, "public", "private-text", "warned", note)
            notes.append(note)
        if notes:
            (stdout or sys.stdout).write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "additionalContext": " ".join(notes)}}) + "\n")
    except Exception as exc:  # never break the session
        try:
            from .capture import _log_error
            _log_error("guard", exc)
        except Exception:
            pass
        try:   # but what the floor and the owner-only registry protect fails closed (T29): every call while the floor
            #      is on or unknown; a session's security settings, the scheduled-tasks tool, a commit, a push, an
            #      owner's gesture and a shell call the guard cannot read; archive_session asks; any other goes on
            p = payload if isinstance(payload, dict) else {}
            if _floor_state() != "off":
                (stdout or sys.stdout).write(json.dumps({"hookSpecificOutput": {
                    "hookEventName": "PreToolUse", "permissionDecision": "deny",
                    "permissionDecisionReason": "brain guard: the locked floor is on (or config.json cannot be "
                                                "read) and the guard failed, so it refuses (ledger/errors.log)"}}) + "\n")
            elif session_setting(str(p.get("tool_name") or ""), p.get("tool_input") or {}):
                (stdout or sys.stdout).write(json.dumps({"hookSpecificOutput": {
                    "hookEventName": "PreToolUse", "permissionDecision": "deny",
                    "permissionDecisionReason": "brain guard: a session's Remote Control or permission mode is the "
                                                "owner's; the guard failed, so it refuses (ledger/errors.log)"}}) + "\n")
            elif ARCHIVE_TOOL.match(str(p.get("tool_name") or "")):
                (stdout or sys.stdout).write(json.dumps({"hookSpecificOutput": {
                    "hookEventName": "PreToolUse", "permissionDecision": "ask",
                    "permissionDecisionReason": "brain guard: archive_session passes without the owner's card only "
                                                "inside its conditions at level auto; the guard failed, so the card asks "
                                                "(ledger/errors.log)"}}) + "\n")
            elif not p:   # no call read (as out of time: a call not read yet is refused)
                _emit(stdout, "deny", f"brain guard: {_error_refusal(f'a call it could not read ({type(exc).__name__})')}.")
            elif (what := _protected_call(p)):
                reason = f"brain guard: {_error_refusal(f'{what} ({type(exc).__name__})')}."
                _emit(stdout, "deny", reason)
                _record_quietly(p, "guard", "error", "denied", reason)
            else:
                _record_quietly(p, "guard", "error", "passed", f"the guard failed ({type(exc).__name__}); the call is "
                                                               "not protected")
        except Exception:
            pass
    return 0
