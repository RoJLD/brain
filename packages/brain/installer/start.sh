#!/bin/sh
# brain start: from a bare machine to a readable installer plan (packages/brain/docs/launch.md, « The first start »).
#
# Your brain's repo is private, so a new machine cannot clone it before the GitHub login. The engine is public: clone it
# with git alone, then run this from the clone. It chains what preflight.sh prints and you would paste: the user-home
# installs, the GitHub login, your brain's clone, the engine's tag checked against your keys, then the preflight again.
#
# A plan by default; --apply does it. It never runs sudo, never asks for a secret itself (gh and claude do
# their own login, in your browser) and never runs the installer: those stay yours, printed by the preflight at the end.
# gh's browser login gives the machine your whole account: a server takes a limited token first, which the plan says, and
# --apply again before that login, with the line that asks for the token.
#
# Exit: 0 when nothing required is missing, 1 when a step failed or a tool is missing, 2 on a usage error.

set -u

usage() {
    cat <<'EOT'
usage: sh start.sh --repo OWNER/REPO [--personal DIR] [--machine NAME] [--apply]

The first start on a bare Linux machine: PowerShell and gh in your home, the GitHub login, your brain's clone, the
engine's tag verified, the Claude login when Claude Code is here, then the preflight. A plan without --apply. On a
server or a container, log in with a limited GitHub token before --apply: the plan prints the line.

  --repo OWNER/REPO  your brain's repo on GitHub
  --personal DIR     where it is cloned (default: ~/REPO)
  --machine NAME     this machine's name, handed to the preflight (default: the host name)
  --apply            do it
  -h, --help         this help

Exit 0 when nothing required is missing, 1 when a step failed or a tool is missing, 2 on a usage error.
EOT
}

bad() { echo "start: $*" >&2; usage >&2; exit 2; }
stop() { echo "stop     $*" >&2; exit 1; }
line() { printf '%-8s %s\n' "$1" "$2"; }
have() { command -v "$1" >/dev/null 2>&1; }

slug=''; personal=''; machine=''; apply=no
while [ $# -gt 0 ]; do
    case $1 in
        -h|--help) usage; exit 0 ;;
        --apply) apply=yes; shift ;;
        --repo|--personal|--machine)
            [ $# -ge 2 ] || bad "$1 needs a value"
            case $1 in --repo) slug=$2 ;; --personal) personal=$2 ;; --machine) machine=$2 ;; esac
            shift 2 ;;
        *) bad "unknown argument: $1" ;;
    esac
done
case $slug in
    '') bad "--repo OWNER/REPO is needed" ;;
    -*|/*|*/|*/*/*|*[!A-Za-z0-9._/-]*) bad "--repo takes OWNER/REPO" ;;
    */*) ;;
    *) bad "--repo takes OWNER/REPO" ;;
esac
case $machine in *[!A-Za-z0-9._-]*) bad "--machine takes letters, digits, '.', '_' and '-'" ;; esac
[ -n "$personal" ] || personal="$HOME/${slug#*/}"
case $personal in /*) ;; *) personal="$PWD/${personal#./}" ;; esac

case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
here=$(cd "$here" && pwd) || exit 1
[ -f "$here/preflight.sh" ] || stop "preflight.sh is not beside this script: run it from the engine's clone"
engine=$(cd "$here/../../.." && pwd)

# what the preflight installs in the home lands here, off the PATH until the next login: this script's gets it, and yours
# is said where a line to paste needs it (the preflight, run from here, cannot see that yours lacks it)
# shellcheck disable=SC2016  # printed as it is typed
case ":$PATH:" in *":$HOME/.local/bin:"*) path_line='' ;; *) path_line='export PATH="$HOME/.local/bin:$PATH"' ;; esac
PATH="$HOME/.local/bin:$PATH"; export PATH

preflight() {
    if [ -n "$machine" ]; then sh "$here/preflight.sh" --personal "$personal" --machine "$machine"
    else sh "$here/preflight.sh" --personal "$personal"; fi
}
# the preflight's user-home installs, as it prints them: its pins and sha256 stay in one place
home_section() { sed -n '/^== 2\. In your home/,/^$/p' | sed -e 1d -e '/^$/d'; }
logged_in() { have gh && gh auth status --hostname github.com >/dev/null 2>&1; }
# the line that asks for a limited token, as the preflight prints it: '' when it finds a login
token_line() { sed -n 's/^ *\((unset GH_TOKEN .*\)$/\1/p' | sed 1q; }
# what a server does in place of the browser login, WHEN; then its lines, each alone, to paste
server_first() {
    line yours "on a server or a container, $1: a limited GitHub token, not the login below. Make it at"
    line '' "https://github.com/settings/personal-access-tokens/new (only this machine's repos, an expiry, Contents and"
    line '' "Pull requests read and write), then paste it where this asks for it, in bash:"
    if [ -n "$token" ]; then
        [ -z "$path_line" ] || printf '%s\n' "$path_line"
        printf '%s\n' "$token"
    else line '' "(gh holds a login here already: packages/brain/docs/launch.md, « The GitHub token », has the line)"; fi
}

# in, ended (claude auth status ends with 0 past the login's end too) or out. Of what claude prints, the end's digits
# alone are kept: the rest names the account. A time of another shape, or no date here: the exit code alone
claude_login() {
    _s=$(claude auth status 2>/dev/null) || { echo out; return; }
    _end=$(printf '%s\n' "$_s" | sed -n 's/.*"loginExpiresAt": *"\([0-9]\{4\}\)-\([0-9][0-9]\)-\([0-9][0-9]\)T\([0-9][0-9]\):\([0-9][0-9]\):\([0-9][0-9]\)[.0-9]*Z".*/\1\2\3\4\5\6/p')
    _now=$(date -u +%Y%m%d%H%M%S 2>/dev/null) || _now=''
    case $_end:$_now in
        :*|*:|*[!0-9:]*) echo in ;;
        *) if [ "$_end" -gt "$_now" ]; then echo in; else echo ended; fi ;;
    esac
}

# the desktop app's copy of the CLI, on a machine it reaches over SSH: its sessions bring their own login. A version's
# name, with the build's hex id or without, and a program this user can run, as the preflight takes it: never a download
# that was cut
lent() {
    for _c in "$HOME"/.claude/remote/ccd-cli/*; do
        case ${_c##*/} in [!0-9vV]*|*[!0-9a-fA-FvV.-]*) continue ;; esac
        if [ -d "$_c" ]; then _c=$_c/claude; fi
        if [ -f "$_c" ] && [ -x "$_c" ]; then return 0; fi
    done
    return 1
}

nl='
'
# signed TAG: refs/tags/TAG carries an SSH signature by a key of your brain's allowed_signers, checked as install.ps1
# and brain update do (brain.tagsig); else $why says what is wrong. The signature covers the tag object, not the ref:
# the object must name TAG itself, and a commit. git picks the verifier from the signature's own type, so verify-tag
# also ends with 0 for an OpenPGP or X.509 one the machine's keyring knows: only ssh-keygen's own line is an answer.
signed() {
    why="refs/tags/$1 is a lightweight tag: no signature"
    [ "$(git -C "$engine" cat-file -t "refs/tags/$1" 2>/dev/null)" = tag ] || return 1
    why="refs/tags/$1 holds the tag object of another name, or of no commit"
    case "$nl$(git -C "$engine" cat-file tag "refs/tags/$1" | sed '/^$/q')$nl" in
        *"${nl}type commit${nl}tag $1$nl"*) ;;
        *) return 1 ;;
    esac
    why=$(git -C "$engine" -c gpg.ssh.allowedSignersFile="$personal/allowed_signers" -c gpg.ssh.program=ssh-keygen \
        verify-tag --raw "refs/tags/$1" 2>&1) || return 1
    case "$nl$why" in *"${nl}Good \"git\" signature for "*) return 0 ;; esac
    why="not an SSH signature:$nl$why"
    return 1
}

report=$(preflight); code=$?
[ "$code" -le 1 ] || stop "the preflight failed (exit $code)"
installs=$(printf '%s\n' "$report" | home_section)
token=$(printf '%s\n' "$report" | token_line)
root_line=$(printf '%s\n' "$report" | sed -n '/^== 1\. As root/{n;p;}')

if [ "$apply" = no ]; then
    echo "brain start: the plan (nothing is changed; --apply does it)"
    if [ -n "$root_line" ]; then line yours "as root, before --apply: $root_line"; fi
    if [ -n "$installs" ]; then line install "in your home, no sudo, each archive checked against its sha256:"; printf '%s\n' "$installs"
    else line ok "nothing to install in your home"; fi
    # gh is not started by a plan: it writes a device id into the home at its first run
    server_first "before --apply (after the installs above, pasted)"
    line login "gh auth login, in your browser, for your own PC: it gives this machine your whole account. Nothing to do"
    line '' "when gh is logged in, by that token too; then gh auth setup-git"
    if [ -e "$personal/.git" ]; then line ok "your brain: $personal"
    else line clone "$slug into $personal"; fi
    line verify "the engine's tag against $personal/allowed_signers"
    line login "claude auth login, in your browser, when Claude Code is here and not logged in"
    line check "the preflight again, and the gestures left: the installer among them"
    exit 0
fi

have git || stop "git is missing; first, as root: $root_line"
if [ -n "$installs" ]; then
    have curl || have wget || stop "curl is missing; first, as root: $root_line"
    line install "in your home, no sudo"
    # each install is one && chain, on one line: sh -e may not stop at a chain's failure, so each line says it
    printf '%s\n' "$installs" | sed 's/$/ || exit 1/' | sh -e ||
        stop "a home install failed; nothing after it was run"
fi
have gh || stop "gh is missing and has no home install here: install it with your package manager"

if logged_in; then line ok "gh is logged in to GitHub"
else
    line login "gh opens GitHub's login in your browser: it gives this machine your whole account"
    server_first "Ctrl-C now"
    line '' "then run this again: that login is found done"
    line login "on your own PC: GitHub shows a code to type in your browser; nothing is typed here but Enter"
    gh auth login --hostname github.com --git-protocol https --web || stop "the GitHub login did not end; run this again"
fi
gh auth setup-git --hostname github.com || stop "gh auth setup-git failed"

if [ -e "$personal/.git" ]; then line ok "your brain: $personal (left as it is)"
else
    line clone "$slug into $personal"
    git clone "https://github.com/$slug.git" "$personal" ||
        stop "the clone failed: is $slug the right name, and does this login read it?"
fi
[ -f "$personal/config.json" ] || stop "$personal has no config.json: not a brain"

# every release tag on the engine's commit, by its ref's own name: a tag refused is never hidden by another one's
tags=$(git -C "$engine" for-each-ref --points-at=HEAD --format='%(refname:strip=2)' 'refs/tags/v*' 2>/dev/null) || tags=''
[ -n "$tags" ] || line warn "the engine's clone is not at a release tag: its signature is not verified"
for tag in $tags; do
    if [ ! -f "$personal/allowed_signers" ]; then line warn "$tag not verified: no allowed_signers in $personal"
    elif ! have ssh-keygen; then line warn "$tag not verified: ssh-keygen is missing (openssh-client)"
    elif signed "$tag"; then line ok "$tag is signed by one of your brain's keys"
    else
        printf '%s\n' "$why" >&2
        stop "$tag is NOT verified as signed by a key of $personal/allowed_signers (the reason above): do not run its installer"
    fi
done

# last, and never a stop: nothing above needs it
claude=none; if have claude; then claude=$(claude_login); fi
if [ "$claude" = in ]; then line ok "Claude Code is logged in"
elif [ "$claude" != ended ] && lent; then line ok "Claude Code comes from the desktop app, with its own login"
elif [ "$claude" != none ]; then
    [ "$claude" = out ] || line login "the Claude login ended: a new one"
    line login "Claude opens your browser, or shows a link to open"
    trap : INT   # Ctrl-C ends that login alone: what follows is still said
    claude auth login || line warn "the Claude login did not end: claude auth login, when you want it"
    trap - INT
else line warn "Claude Code is not here: install it (https://code.claude.com/docs/en/setup), then run this again"
fi

echo
[ -z "$path_line" ] || { line yours "first, in this shell, where pwsh and gh are not on the PATH yet:"; printf '%s\n\n' "$path_line"; }
preflight
