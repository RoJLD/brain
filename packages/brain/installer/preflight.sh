#!/bin/sh
# brain preflight: stage 0 of a launch (packages/brain/docs/launch.md).
#
# Before the engine is installed, with nothing but a POSIX shell: lists what this machine lacks with the command for
# each (one root line for all the system packages, the user-home install where there is one) and prints the owner's
# gesture sheet in order. It changes nothing: it never runs sudo, never downloads, never writes a file. Run it on the
# machine it checks: `sh preflight.sh --help`.
#
# Exit: 0 when nothing required is missing (gestures may be left), 1 when a required tool is missing, 2 on a usage
# error. BRAIN_PREFLIGHT_ROOT reads another root's /etc/os-release and libraries (the tests; a mounted image).

set -u

# The user-home installs: a version and the sha256 of each archive, pinned here, so that the tag's signature covers
# them (the vendors' own release files: PowerShell's hashes.sha256, gh's checksums.txt).
PWSH_VERSION=7.6.11
PWSH_SHA256_X64=8c0150127a24e1d2058b725d205fde9c64217934f9ff7bb1b5e14ccc68a2d798
PWSH_SHA256_ARM64=92e565d57588b625d3f086b94101bc5b1250cc22d07f50b02b1f7313fee7ebb0
PWSH_SHA256_MUSL_X64=7327250d33634acefd802b007a2e05f70b9cde1aace7ffa1d812b31d47dac735
GH_VERSION=2.106.1
GH_SHA256_AMD64=1bbab1a7006c882dcfb729ea48dd592958b0a681b38da26692018f941955266d
GH_SHA256_ARM64=b661012cb007e5bb27ddc95946c1a4280d266f93af0c99cae7623b7480b72024
PYTHON_MIN=3.10
ENGINE_REPO=https://github.com/RoJLD/brain.git

usage() {
    cat <<'EOF'
usage: sh preflight.sh [--tag vX.Y.Z] [--engine-dir DIR] [--personal DIR] [--machine NAME]

Stage 0 of a launch: what this machine lacks, with the command for each, and the owner's gestures in order (sudo,
the GitHub login, the installer, git's identity, the seat, the alerts pass). Changes nothing.

  --tag TAG         the engine's tag the installer lines name (default: this checkout's version, else vX.Y.Z)
  --engine-dir DIR  the engine's clone (default: the checkout this script runs from, else ~/brain-engine)
  --personal DIR    your brain's folder on this machine: the installer lines carry -Personal DIR, and the tag is
                    verified against its allowed_signers
  --machine NAME    this machine's name for BRAIN_MACHINE (default: the host name)
  -h, --help        this help

Exit 0 when nothing required is missing, 1 when something is, 2 on a usage error.
EOF
}

# ---------------------------------------------------------------- helpers

# A value written into a printed shell command: kept as is when it holds only safe characters, else single-quoted
# (a ' becomes '\''); a newline stays inside the quotes.
shq() {
    case $1 in
        '') printf "''" ;;
        *[!A-Za-z0-9_./:@%+=,-]*)
            _shq=$(printf '%s' "$1" | sed "s/'/'\\\\''/g"; printf x)
            printf "'%s'" "${_shq%x}" ;;
        *) printf '%s' "$1" ;;
    esac
}

have() { command -v "$1" >/dev/null 2>&1; }

line() { printf '%-8s %s\n' "$1" "$2"; }

# os-release's value of a key, its quotes removed
osval() {
    [ -r "$os_release" ] || return 0
    sed -n "s/^$1=//p" "$os_release" | sed -e '1!d' -e 's/^["'"'"']//' -e 's/["'"'"']$//'
}

# "3.12" -> 312, for a comparison
vnum() {
    _maj=${1%%.*}; _rest=${1#*.}; _min=${_rest%%.*}
    case $_maj$_min in *[!0-9]*|'') echo 0; return ;; esac
    echo $((_maj * 100 + _min))
}

ROOT_PKGS=''
add_pkg() { case " $ROOT_PKGS " in *" $1 "*) ;; *) ROOT_PKGS="${ROOT_PKGS:+$ROOT_PKGS }$1" ;; esac; }
ROOT_EXTRA=''
HOME_STEPS=''
add_home() { HOME_STEPS="${HOME_STEPS}$1
"; }
MISSING=0

# ---------------------------------------------------------------- arguments

tag=''; engine_dir=''; personal=''; machine=''
while [ $# -gt 0 ]; do
    case $1 in
        -h|--help) usage; exit 0 ;;
        --tag|--engine-dir|--personal|--machine)
            [ $# -ge 2 ] || { echo "preflight: $1 needs a value" >&2; usage >&2; exit 2; }
            case $1 in
                --tag) tag=$2 ;; --engine-dir) engine_dir=$2 ;; --personal) personal=$2 ;; --machine) machine=$2 ;;
            esac
            shift 2 ;;
        *) echo "preflight: unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
done
case $machine in
    *[!A-Za-z0-9._-]*) echo "preflight: --machine takes letters, digits, '.', '_' and '-'" >&2; exit 2 ;;
esac

ROOT=${BRAIN_PREFLIGHT_ROOT:-}
os_release="$ROOT/etc/os-release"
[ -r "$os_release" ] || os_release="$ROOT/usr/lib/os-release"

case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
here=$(cd "$here" 2>/dev/null && pwd) || here=''
checkout=''
if [ -n "$here" ] && [ -f "$here/install.ps1" ] && [ -f "$here/../src/brain/__init__.py" ]; then
    checkout=$(cd "$here/../../.." && pwd)
fi
if [ -z "$tag" ]; then
    if [ -n "$checkout" ]; then
        _v=$(sed -n 's/^__version__ = "\([^"]*\)".*/\1/p' "$checkout/packages/brain/src/brain/__init__.py")
        [ -n "$_v" ] && tag="v$_v"
    fi
    [ -n "$tag" ] || tag=vX.Y.Z
fi
[ -n "$engine_dir" ] || engine_dir=${checkout:-$HOME/brain-engine}

user=$(id -un 2>/dev/null || echo "${USER:-user}")
uid=$(id -u 2>/dev/null || echo 1000)
kernel=$(uname -s 2>/dev/null || echo unknown)
arch=$(uname -m 2>/dev/null || echo unknown)
[ -n "$machine" ] || machine=$(uname -n 2>/dev/null || echo '')
case $machine in ''|*[!A-Za-z0-9._-]*) machine='<name>' ;; esac

os_id=$(osval ID); os_version=$(osval VERSION_ID)
musl=no
case $os_id in alpine) musl=yes ;; esac
for _f in "$ROOT"/lib/ld-musl-*; do [ -e "$_f" ] && musl=yes; done

pm=''
for _p in apt-get dnf yum zypper apk pacman brew; do
    if have "$_p"; then pm=$_p; break; fi
done

# A tool's package, per package manager ('' when the manager has none by that name).
pkg() {
    case $pm:$1 in
        apt-get:venv) echo python3-venv ;;
        apt-get:cron) echo cron ;;
        dnf:cron|yum:cron|zypper:cron|pacman:cron) echo cronie ;;
        apk:cron|brew:cron|*:venv) echo '' ;;
        pacman:python3|brew:python3) echo python ;;
        *) echo "$1" ;;
    esac
}

home=$HOME
local_bin="$home/.local/bin"
cache="$home/.cache/brain-preflight"

echo "brain preflight $tag: stage 0 of a launch; it checks and prints, and changes nothing"
_os=${os_id:-$kernel}${os_version:+ $os_version}
line machine "$_os ($arch), package manager ${pm:-none found}, user $user, home $home"

# ---------------------------------------------------------------- the tools

# sh itself is here; bash runs the Claude Code hooks
if have bash; then line ok bash; else line missing "bash: the Claude Code hooks run under it"; add_pkg bash; MISSING=1; fi

if have git; then
    line ok "$(git --version 2>/dev/null | sed 's/^git version /git /')"
else
    line missing "git: your brain and the engine are git repos"; add_pkg git; MISSING=1
fi

py=''
for _c in python3 python; do have "$_c" && { py=$_c; break; }; done
if [ -z "$py" ]; then
    line missing "python3 $PYTHON_MIN or later: the brain command's venv"; add_pkg "$(pkg python3)"
    _v=$(pkg venv); [ -n "$_v" ] && add_pkg "$_v"
    MISSING=1
else
    pyv=$("$py" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo 0.0)
    if [ "$(vnum "$pyv")" -lt "$(vnum "$PYTHON_MIN")" ]; then
        line missing "python3 $PYTHON_MIN or later: $py is $pyv (a newer one from your distribution, or uv's)"
        MISSING=1
    elif "$py" -c 'import venv, ensurepip' >/dev/null 2>&1; then
        line ok "$py $pyv (venv)"
    else
        _v=$(pkg venv)
        line missing "${_v:-venv}: $py $pyv cannot make a venv (ensurepip is missing)"
        if [ -n "$_v" ]; then add_pkg "$_v"; else add_pkg "$(pkg python3)"; fi
        MISSING=1
    fi
fi

fetch=''
if have curl; then fetch=curl; elif have wget; then fetch=wget; fi
need_fetch=no

# fetch_line FILE URL: the download command, by the tool this machine has
fetch_line() {
    if [ "$fetch" = wget ]; then printf 'wget -qO %s %s' "$(shq "$1")" "$(shq "$2")"
    else printf 'curl -fsSLo %s %s' "$(shq "$1")" "$(shq "$2")"; fi
}

# home_install NAME DIR URL FILE SHA256 BIN_IN_DIR: the commands, chained, that stop at the first failure
home_install() {
    _dir=$2; _file="$cache/$4"
    add_home "# $1, in your home (no sudo)"
    add_home "mkdir -p $(shq "$_dir") $(shq "$local_bin") $(shq "$cache") && \\"
    add_home "  $(fetch_line "$_file" "$3") && \\"
    add_home "  printf '%s  %s\\n' $5 $(shq "$_file") | sha256sum -c - && \\"
    add_home "  tar -xzf $(shq "$_file") -C $(shq "$_dir") && \\"
    add_home "  chmod +x $(shq "$_dir/$6") && ln -sf $(shq "$_dir/$6") $(shq "$local_bin/${6##*/}")"
}

pwsh_arch=''; gh_arch=''; pwsh_sum=''; gh_sum=''
case $arch in
    x86_64|amd64)
        gh_arch=amd64; gh_sum=$GH_SHA256_AMD64
        if [ "$musl" = yes ]; then pwsh_arch='musl-x64'; pwsh_sum=$PWSH_SHA256_MUSL_X64
        else pwsh_arch=x64; pwsh_sum=$PWSH_SHA256_X64; fi ;;
    aarch64|arm64)
        gh_arch=arm64; gh_sum=$GH_SHA256_ARM64
        if [ "$musl" = no ]; then pwsh_arch=arm64; pwsh_sum=$PWSH_SHA256_ARM64; fi ;;
esac
[ "$kernel" = Linux ] || { pwsh_arch=''; gh_arch=''; }

pwsh_found=''
if have pwsh; then pwsh_found=pwsh; elif [ -x "$local_bin/pwsh" ]; then pwsh_found="$local_bin/pwsh"; fi
if [ -n "$pwsh_found" ]; then
    # shellcheck disable=SC2016  # $PSVersionTable is PowerShell's, not this shell's
    line ok "pwsh $("$pwsh_found" -NoProfile -NoLogo -Command '$PSVersionTable.PSVersion.ToString()' 2>/dev/null || echo '(version not read)')"
elif [ -n "$pwsh_arch" ]; then
    line missing "pwsh: the installer's language; PowerShell $PWSH_VERSION in your home, no sudo (below)"
    home_install "PowerShell $PWSH_VERSION" "$home/.local/share/powershell/$PWSH_VERSION" \
        "https://github.com/PowerShell/PowerShell/releases/download/v$PWSH_VERSION/powershell-$PWSH_VERSION-linux-$pwsh_arch.tar.gz" \
        "powershell-$PWSH_VERSION-linux-$pwsh_arch.tar.gz" "$pwsh_sum" pwsh
    need_fetch=yes; MISSING=1
    if [ "$musl" = no ]; then
        icu=no
        for _f in "$ROOT"/usr/lib/*/libicuuc.so.* "$ROOT"/usr/lib64/libicuuc.so.* "$ROOT"/usr/lib/libicuuc.so.* \
                  "$ROOT"/lib/*/libicuuc.so.*; do
            [ -e "$_f" ] && { icu=yes; break; }
        done
        if [ "$icu" = no ]; then
            line warn "no ICU library: pwsh then runs with DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1 (export it in ~/.profile), or install your distribution's ICU package"
        fi
    fi
else
    line missing "pwsh: the installer's language; no user-home archive for $kernel $arch here: your package manager's (docs/install.md), or the installation by hand without pwsh"
    MISSING=1
fi

gh_found=''
if have gh; then gh_found=gh; elif [ -x "$local_bin/gh" ]; then gh_found="$local_bin/gh"; fi
if [ -n "$gh_found" ]; then
    line ok "$("$gh_found" --version 2>/dev/null | sed -e '1!d' -e 's/ (.*//' -e 's/ version / /')"
elif [ -n "$gh_arch" ]; then
    line missing "gh (optional): the GitHub login and the PRs; gh $GH_VERSION in your home, no sudo (below)"
    home_install "gh $GH_VERSION" "$home/.local/share/gh" \
        "https://github.com/cli/cli/releases/download/v$GH_VERSION/gh_${GH_VERSION}_linux_$gh_arch.tar.gz" \
        "gh_${GH_VERSION}_linux_$gh_arch.tar.gz" "$gh_sum" "gh_${GH_VERSION}_linux_$gh_arch/bin/gh"
    need_fetch=yes
else
    line missing "gh (optional): the GitHub login and the PRs; your package manager's gh"
fi

if [ "$need_fetch" = yes ]; then
    if [ -z "$fetch" ]; then
        line missing "curl: the user-home downloads"; add_pkg curl; fetch=curl; MISSING=1
    fi
    have tar || { line missing "tar: the user-home archives"; add_pkg tar; MISSING=1; }
    have sha256sum || line warn "no sha256sum: check the archives' sha256 another way before extracting them"
fi

claude=''
if have claude; then claude=$(command -v claude)
elif [ -x "$local_bin/claude" ]; then claude="$local_bin/claude"
else
    for _f in "$home"/.claude/remote/ccd-cli/*/claude; do [ -x "$_f" ] && claude=$_f; done
fi
claude_flag=''
if [ -n "$claude" ]; then
    line ok "claude $claude"
    case $claude in "$home"/.claude/remote/*) claude_flag=" -Claude $(shq "$claude")" ;; esac
else
    line missing "claude (optional): the Claude Code steps of the installer; open a session on this machine from the desktop app over SSH once (its CLI lands in ~/.claude/remote/ccd-cli/<version>), or install Claude Code (Anthropic's docs)"
fi

case ":$PATH:" in
    *":$local_bin:"*) ;;
    *) line warn "$local_bin is not on the PATH: most distributions' ~/.profile adds it at the next login once it exists" ;;
esac

# the alerts pass's scheduler: a systemd user timer kept running by lingering, else the crontab
linger=''
if have loginctl; then
    _l=$(loginctl show-user "$user" --property=Linger 2>/dev/null || true)
    case $_l in Linger=yes) linger=yes ;; Linger=no) linger=no ;; esac
fi
if [ "$linger" = yes ]; then
    line ok "lingering on: the alerts pass's user timer runs while you are logged out"
elif [ "$linger" = no ]; then
    line todo "lingering off: in the root line (loginctl enable-linger)"
    ROOT_EXTRA="loginctl enable-linger $(shq "$user")"
elif have crontab; then
    line ok "crontab (no user systemd here: the alerts pass goes to the crontab)"
else
    _c=$(pkg cron)
    line missing "crontab (no user systemd here: the alerts pass needs a crontab)${_c:+; in the root line}"
    [ -n "$_c" ] && add_pkg "$_c"
fi

# ---------------------------------------------------------------- the root line and the home installs

root_line=''
if [ -n "$ROOT_PKGS" ] || [ -n "$ROOT_EXTRA" ]; then
    _install=''
    if [ -n "$ROOT_PKGS" ]; then
        case $pm in
            apt-get) _install="apt-get update && apt-get install -y $ROOT_PKGS" ;;
            dnf|yum) _install="$pm install -y $ROOT_PKGS" ;;
            zypper) _install="zypper --non-interactive install $ROOT_PKGS" ;;
            apk) _install="apk add $ROOT_PKGS" ;;
            pacman) _install="pacman -S --needed --noconfirm $ROOT_PKGS" ;;
            brew) _install='' ;;
            *) _install="<your package manager> install $ROOT_PKGS" ;;
        esac
    fi
    _cmd=$_install
    [ -n "$ROOT_EXTRA" ] && _cmd="${_cmd:+$_cmd && }$ROOT_EXTRA"
    if [ "$pm" = brew ] && [ -n "$ROOT_PKGS" ]; then
        echo
        echo "== Homebrew (no sudo) =="
        echo "brew install $ROOT_PKGS"
    fi
    if [ -n "$_cmd" ]; then
        if [ "$uid" = 0 ]; then root_line="sh -c $(shq "$_cmd")"
        elif have sudo; then root_line="sudo sh -c $(shq "$_cmd")"
        else root_line="su -c $(shq "$_cmd")"; fi
        echo
        echo "== 1. As root, once: one line for all =="
        echo "$root_line"
    fi
fi
if [ -n "$HOME_STEPS" ]; then
    echo
    echo "== 2. In your home, no sudo (each archive checked against its sha256 before it is extracted) =="
    printf '%s' "$HOME_STEPS"
fi

# ---------------------------------------------------------------- the owner's gestures

mark() { if [ "$1" = yes ]; then printf '[done]'; else printf '[todo]'; fi; }
n=0
gesture() { n=$((n + 1)); printf '\n%d. %s %s\n' "$n" "$1" "$2"; }
say() { printf '   %s\n' "$1"; }

echo
echo "== The owner's gestures, in order (yours: a password, a secret, an account or a change of ~/.claude) =="

if [ -n "$root_line" ]; then
    gesture '[todo]' "sudo: the root line above, once (system packages${ROOT_EXTRA:+, then the lingering of the alerts pass})"
else
    gesture '[done]' "sudo: nothing needs root here"
fi

gh_ok=no
if [ -n "${GH_TOKEN:-}${GITHUB_TOKEN:-}" ]; then gh_ok=yes
elif [ -n "$gh_found" ] && "$gh_found" auth token >/dev/null 2>&1; then gh_ok=yes; fi
gesture "$(mark $gh_ok)" "the GitHub login (a secret: typed by you, never stored by this script)"
if [ "$gh_ok" = no ]; then
    say "on your own PC:             gh auth login && gh auth setup-git"
    say "on a server or a container: a fine-grained token limited to this machine's repos, with an expiry, created by you"
    say "                            on github.com; then: gh auth login --with-token && gh auth setup-git (paste it, then Ctrl-D)"
fi

installed=no
if have brain || [ -x "$home/.brain/venv/bin/brain" ]; then installed=yes; fi
_inst="pwsh -NoProfile -File $(shq "$engine_dir/packages/brain/installer/install.ps1")"
[ -n "$personal" ] && _inst="$_inst -Personal $(shq "$personal")"
_inst="$_inst$claude_flag"
gesture "$(mark $installed)" "the installer: a plan, read, then -Apply (it changes ~/.claude)"
if [ -n "${BRAIN_MACHINE:-}" ]; then
    say "BRAIN_MACHINE is set: the ledgers carry it"
else
    say "first, name the machine before its first ledger line:"
    say "printf '%s\\n' $(shq "export BRAIN_MACHINE=$machine") >> ~/.profile && . ~/.profile"
fi
if [ -n "$personal" ] && [ ! -d "$personal" ]; then
    say "your brain, once the GitHub login is done: gh repo clone <owner>/<your brain> $(shq "$personal")"
fi
if [ ! -f "$engine_dir/packages/brain/installer/install.ps1" ]; then
    say "the engine at its tag (docs/install.md, Linux 2): git clone --branch $(shq "$tag") $ENGINE_REPO $(shq "$engine_dir")"
fi
if [ -n "$personal" ]; then
    say "git -C $(shq "$engine_dir") -c gpg.ssh.allowedSignersFile=$(shq "$personal/allowed_signers") verify-tag $(shq "$tag")"
fi
say "$_inst            # the plan: read it"
say "$_inst -Apply     # yours"
say "exec \"\$SHELL\" -l && brain --version"

git_ok=no
if have git && [ -n "$(git config --global user.name 2>/dev/null)" ] && [ -n "$(git config --global user.email 2>/dev/null)" ]; then
    git_ok=yes
fi
gesture "$(mark $git_ok)" "git's identity (your name on the commits)"
if [ "$git_ok" = no ]; then
    say 'git config --global user.name "Your Name"'
    say 'git config --global user.email "you@example.com"'
fi

gesture '[todo]' "the seat: this machine, its harness and the account it works on (brain seat says whether one is declared)"
say "brain seat set <account> --default            # the plan"
say "brain seat set <account> --default --apply    # yours, in your own terminal"

topic=no
if [ -n "${BRAIN_NTFY_TOPIC:-}" ]; then topic=yes
elif [ -r "$home/.profile" ] && grep -q '^[[:space:]]*export[[:space:]]\{1,\}BRAIN_NTFY_TOPIC=' "$home/.profile"; then topic=yes; fi
armed=no
[ "$topic" = yes ] && [ "$linger" != no ] && armed=yes
gesture "$(mark $armed)" "arming the alerts pass (the one schedule every machine gets)"
if [ "$linger" = no ]; then say "lingering: in the root line of gesture 1"; fi
if [ "$topic" = no ]; then
    say "the notification topic, a key: add the line export BRAIN_NTFY_TOPIC=<your topic> to ~/.profile yourself"
fi
say "then the installer's -Apply again installs the schedule; brain schedule list shows it"

echo
if [ "$MISSING" = 0 ]; then
    echo "ready    nothing required is missing; the gestures above are left"
else
    echo "missing  a required tool: the root line and the home installs above, then run this again"
fi
exit "$MISSING"
