#!/bin/sh
# brain start: from a bare machine to a readable installer plan (packages/brain/docs/launch.md, « The first start »).
#
# Your brain's repo is private, so a new machine cannot clone it before the GitHub login. The engine is public: clone it
# with git alone, then run this from the clone. It chains what preflight.sh prints and you would paste: the user-home
# installs, the GitHub login, your brain's clone, the engine's tag checked against your keys, then the preflight again.
#
# A plan by default; --apply does it. It never runs sudo, never asks for a secret itself (gh does the login, in your
# browser) and never runs the installer: those stay yours, printed by the preflight at the end.
#
# Exit: 0 when nothing required is missing, 1 when a step failed or a tool is missing, 2 on a usage error.

set -u

usage() {
    cat <<'EOT'
usage: sh start.sh --repo OWNER/REPO [--personal DIR] [--machine NAME] [--apply]

The first start on a bare Linux machine: PowerShell and gh in your home, the GitHub login, your brain's clone, the
engine's tag verified, then the preflight. A plan without --apply.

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

# what the preflight installs in the home lands here, off the PATH until the next login
PATH="$HOME/.local/bin:$PATH"; export PATH

preflight() {
    if [ -n "$machine" ]; then sh "$here/preflight.sh" --personal "$personal" --machine "$machine"
    else sh "$here/preflight.sh" --personal "$personal"; fi
}
# the preflight's user-home installs, as it prints them: its pins and sha256 stay in one place
home_section() { sed -n '/^== 2\. In your home/,/^$/p' | sed -e 1d -e '/^$/d'; }
logged_in() { have gh && gh auth status --hostname github.com >/dev/null 2>&1; }

report=$(preflight); code=$?
[ "$code" -le 1 ] || stop "the preflight failed (exit $code)"
installs=$(printf '%s\n' "$report" | home_section)
root_line=$(printf '%s\n' "$report" | sed -n '/^== 1\. As root/{n;p;}')

if [ "$apply" = no ]; then
    echo "brain start: the plan (nothing is changed; --apply does it)"
    if [ -n "$root_line" ]; then line yours "as root, before --apply: $root_line"; fi
    if [ -n "$installs" ]; then line install "in your home, no sudo, each archive checked against its sha256:"; printf '%s\n' "$installs"
    else line ok "nothing to install in your home"; fi
    # gh is not started by a plan: it writes a device id into the home at its first run
    line login "gh auth login, in your browser, unless gh is already logged in; then gh auth setup-git"
    if [ -e "$personal/.git" ]; then line ok "your brain: $personal"
    else line clone "$slug into $personal"; fi
    line verify "the engine's tag against $personal/allowed_signers"
    line check "the preflight again, and the gestures left: the installer among them"
    exit 0
fi

have git || stop "git is missing; first, as root: $root_line"
if [ -n "$installs" ]; then
    have curl || have wget || stop "curl is missing; first, as root: $root_line"
    line install "in your home, no sudo"
    printf '%s\n' "$installs" | sh -e || stop "a home install failed; nothing after it was run"
fi
have gh || stop "gh is missing and has no home install here: install it with your package manager"

if logged_in; then line ok "gh is logged in to GitHub"
else
    line login "GitHub shows a code to type in your browser; nothing is typed here but Enter"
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

tag=$(git -C "$engine" describe --tags --exact-match --match 'v*' HEAD 2>/dev/null) || tag=''
if [ -z "$tag" ]; then line warn "the engine's clone is not at a release tag: its signature is not verified"
elif [ ! -f "$personal/allowed_signers" ]; then line warn "$tag not verified: no allowed_signers in $personal"
elif ! have ssh-keygen; then line warn "$tag not verified: ssh-keygen is missing (openssh-client)"
elif git -C "$engine" -c gpg.format=ssh -c gpg.ssh.allowedSignersFile="$personal/allowed_signers" \
        verify-tag "$tag"; then line ok "$tag is signed by one of your brain's keys"
else stop "$tag is NOT verified as signed by a key of $personal/allowed_signers (git's reason above): do not run its installer"; fi

echo
preflight
