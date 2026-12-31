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
pwsh_version=7.6.11
pwsh_sha256_x64=8c0150127a24e1d2058b725d205fde9c64217934f9ff7bb1b5e14ccc68a2d798
pwsh_sha256_arm64=92e565d57588b625d3f086b94101bc5b1250cc22d07f50b02b1f7313fee7ebb0
pwsh_sha256_musl_x64=7327250d33634acefd802b007a2e05f70b9cde1aace7ffa1d812b31d47dac735
gh_version=2.106.1
gh_sha256_amd64=1bbab1a7006c882dcfb729ea48dd592958b0a681b38da26692018f941955266d
gh_sha256_arm64=b661012cb007e5bb27ddc95946c1a4280d266f93af0c99cae7623b7480b72024
python_min=3.10
engine_repo=https://github.com/RoJLD/brain.git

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
# (a ' becomes '\''); a newline stays inside the quotes. The shell alone: no sed, whose last newline differs.
shq() {
    case $1 in
        '') printf "''" ;;
        *[!A-Za-z0-9_./:@%+=,-]*)
            _rest=$1; _out=''
            while :; do
                case $_rest in
                    *\'*) _out="$_out${_rest%%\'*}'\\''"; _rest=${_rest#*\'} ;;
                    *) _out="$_out$_rest"; break ;;
                esac
            done
            printf "'%s'" "$_out" ;;
        *) printf '%s' "$1" ;;
    esac
}

# a path made absolute against the current folder (a printed command may run from elsewhere: git -C)
absolute() { case $1 in ''|/*) printf '%s' "$1" ;; *) printf '%s/%s' "$PWD" "${1#./}" ;; esac; }

# "7.10.2" > "7.9.0": dotted numbers compared field by field (an empty or a non-numeric field counts 0)
newer() {
    _a=$1; _b=$2
    while [ -n "$_a$_b" ]; do
        _x=${_a%%.*}; _y=${_b%%.*}
        case $_x in ''|*[!0-9]*) _x=0 ;; esac
        case $_y in ''|*[!0-9]*) _y=0 ;; esac
        [ "$_x" -gt "$_y" ] && return 0
        [ "$_x" -lt "$_y" ] && return 1
        case $_a in *.*) _a=${_a#*.} ;; *) _a='' ;; esac
        case $_b in *.*) _b=${_b#*.} ;; *) _b='' ;; esac
    done
    return 1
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

root_pkgs=''
add_pkg() { case " $root_pkgs " in *" $1 "*) ;; *) root_pkgs="${root_pkgs:+$root_pkgs }$1" ;; esac; }
root_extra=''
home_steps=''; home_names=''
add_home() { home_steps="${home_steps}$1
"; }
missing=0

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

root=${BRAIN_PREFLIGHT_ROOT:-}
os_release="$root/etc/os-release"
[ -r "$os_release" ] || os_release="$root/usr/lib/os-release"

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
engine_dir=$(absolute "$engine_dir"); personal=$(absolute "$personal")

user=$(id -un 2>/dev/null || echo "${USER:-user}")
uid=$(id -u 2>/dev/null || echo 1000)
kernel=$(uname -s 2>/dev/null || echo unknown)
arch=$(uname -m 2>/dev/null || echo unknown)
[ -n "$machine" ] || machine=$(uname -n 2>/dev/null || echo '')
case $machine in ''|*[!A-Za-z0-9._-]*) machine='' ;; esac

# the file a login shell reads (bash: the first of .bash_profile, .bash_login, .profile; sh: .profile), where the
# machine's name and the topic must be for the scheduled runs (bash -lc) to see them
login_file="$HOME/.profile"
for _f in "$HOME/.bash_profile" "$HOME/.bash_login"; do
    if [ -e "$_f" ]; then login_file=$_f; break; fi
done
# shellcheck disable=SC2088  # a name to show, never expanded
case $login_file in "$HOME"/*) login_name="~/${login_file#"$HOME"/}" ;; *) login_name=$login_file ;; esac

os_id=$(osval ID); os_version=$(osval VERSION_ID)
musl=no
case $os_id in alpine) musl=yes ;; esac
for _f in "$root"/lib/ld-musl-*; do [ -e "$_f" ] && musl=yes; done

pm=''
for _p in apt-get dnf yum zypper apk pacman brew; do
    if have "$_p"; then pm=$_p; break; fi
done

# A tool's package, per package manager ('' when the manager has none by that name).
pkg() {
    case $pm:$1 in
        apt-get:venv) echo python3-venv ;;
        apt-get:cron) echo cron ;;
        apt-get:icu) echo libicu-dev ;;   # its versioned runtime (libicu74, ...) comes with it, whatever the release
        dnf:icu|yum:icu|zypper:icu) echo libicu ;;
        apk:icu) echo icu-libs ;;
        brew:icu) echo '' ;;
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
if have bash; then line ok bash; else line missing "bash: the Claude Code hooks run under it"; add_pkg bash; missing=1; fi

if have git; then
    line ok "$(git --version 2>/dev/null | sed 's/^git version /git /')"
else
    line missing "git: your brain and the engine are git repos"; add_pkg git; missing=1
fi

# the version PYTHON answers ("3.12"; 0.0 when it does not run): isolated (-I) and from /, so that no module of the
# current folder, no PYTHON* variable and no user site runs
py_version() { (cd / && "$1" -I -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null) || echo 0.0; }
recent() { [ "$(vnum "$1")" -ge "$(vnum "$python_min")" ]; }
# PYTHON can make a venv (Debian's and Ubuntu's python3 has no ensurepip without python3-venv)
makes_venv() { (cd / && "$1" -I -c 'import venv, ensurepip') >/dev/null 2>&1; }

# uv's Python $python_min or later that makes a venv, as install.ps1 looks for it (uv on the PATH, else in ~/.local/bin or ~/.cargo/bin;
# its first Python 3, else each minor version down to 3.10): its path, nothing when it has none. It downloads nothing
# and leaves no cache.
uv_python() {
    _uv=''
    for _c in uv "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do have "$_c" && { _uv=$_c; break; }; done
    [ -n "$_uv" ] || return 0
    for _r in 3 3.20 3.19 3.18 3.17 3.16 3.15 3.14 3.13 3.12 3.11 3.10; do
        _p=$(cd / && UV_PYTHON_DOWNLOADS=never "$_uv" python find --no-cache --system --no-project "$_r" 2>/dev/null) || continue
        if [ -n "$_p" ] && recent "$(py_version "$_p")" && makes_venv "$_p"; then printf '%s' "$_p"; return 0; fi
    done
}

py=''; pyv=0.0
for _c in python3 python; do have "$_c" && { py=$_c; break; }; done
[ -z "$py" ] || pyv=$(py_version "$py")
if ! recent "$pyv" || ! makes_venv "$py"; then
    _p=$(uv_python)
    if [ -n "$_p" ]; then py=$_p; pyv=$(py_version "$py"); fi
fi
if [ -z "$py" ]; then
    line missing "python3 $python_min or later: the brain command's venv"; add_pkg "$(pkg python3)"
    _v=$(pkg venv); [ -n "$_v" ] && add_pkg "$_v"
    missing=1
else
    if ! recent "$pyv"; then
        line missing "python3 $python_min or later: $py is $pyv (a newer one from your distribution, or uv's: uv python install 3.12)"
        missing=1
    elif makes_venv "$py"; then
        line ok "$py $pyv (venv)"
    else
        _v=$(pkg venv)
        line missing "${_v:-venv}: $py $pyv cannot make a venv (ensurepip is missing)"
        if [ -n "$_v" ]; then add_pkg "$_v"; else add_pkg "$(pkg python3)"; fi
        missing=1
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

# home_install NAME DIR URL FILE SHA256 BIN_IN_DIR: the commands, chained, that stop at the first failure; one line,
# which a phone pastes whole
home_install() {
    _dir=$2; _file="$cache/$4"
    home_names="${home_names:+$home_names, }$1"
    _do="mkdir -p $(shq "$_dir") $(shq "$local_bin") $(shq "$cache") && $(fetch_line "$_file" "$3")"
    _do="$_do && printf '%s  %s\\n' $5 $(shq "$_file") | sha256sum -c - && tar -xzf $(shq "$_file") -C $(shq "$_dir")"
    add_home "$_do && chmod +x $(shq "$_dir/$6") && ln -sf $(shq "$_dir/$6") $(shq "$local_bin/${6##*/}")"
}

pwsh_arch=''; gh_arch=''; pwsh_sum=''; gh_sum=''
case $arch in
    x86_64|amd64)
        gh_arch=amd64; gh_sum=$gh_sha256_amd64
        if [ "$musl" = yes ]; then pwsh_arch='musl-x64'; pwsh_sum=$pwsh_sha256_musl_x64
        else pwsh_arch=x64; pwsh_sum=$pwsh_sha256_x64; fi ;;
    aarch64|arm64)
        gh_arch=arm64; gh_sum=$gh_sha256_arm64
        if [ "$musl" = no ]; then pwsh_arch=arm64; pwsh_sum=$pwsh_sha256_arm64; fi ;;
esac
[ "$kernel" = Linux ] || { pwsh_arch=''; gh_arch=''; }

# pwsh is never started here: a PowerShell host writes its caches into the home and reports its start to its vendor.
# Its version is read from the folder it is installed in, and the ICU library it needs to start is looked for.
pwsh_found=''
if have pwsh; then pwsh_found=$(command -v pwsh); elif [ -x "$local_bin/pwsh" ]; then pwsh_found="$local_bin/pwsh"; fi
if [ -n "$pwsh_found" ]; then
    _real=$pwsh_found
    have readlink && _real=$(readlink -f "$pwsh_found" 2>/dev/null || printf '%s' "$pwsh_found")
    _ver=${_real%/pwsh}; _ver=${_ver##*/}
    case $_ver in [0-9]*) line ok "pwsh $_ver ($pwsh_found)" ;; *) line ok "pwsh $pwsh_found" ;; esac
elif [ -n "$pwsh_arch" ]; then
    line missing "pwsh: the installer's language; PowerShell $pwsh_version in your home, no sudo (below)"
    home_install "PowerShell $pwsh_version" "$home/.local/share/powershell/$pwsh_version" \
        "https://github.com/PowerShell/PowerShell/releases/download/v$pwsh_version/powershell-$pwsh_version-linux-$pwsh_arch.tar.gz" \
        "powershell-$pwsh_version-linux-$pwsh_arch.tar.gz" "$pwsh_sum" pwsh
    need_fetch=yes; missing=1
else
    line missing "pwsh: the installer's language; no user-home archive for $kernel $arch here: your package manager's (docs/install.md), or the installation by hand without pwsh"
    missing=1
fi
if [ "$kernel" = Linux ] && { [ -n "$pwsh_found" ] || [ -n "$pwsh_arch" ]; }; then
    icu=no
    for _f in "$root"/usr/lib/*/libicuuc.so.* "$root"/usr/lib64/libicuuc.so.* "$root"/usr/lib/libicuuc.so.* \
              "$root"/lib/*/libicuuc.so.*; do
        if [ -e "$_f" ]; then icu=yes; break; fi
    done
    if [ "$icu" = no ]; then
        _i=$(pkg icu)
        line missing "ICU: pwsh does not start without it${_i:+; in the root line ($_i)}"
        [ -n "$_i" ] && add_pkg "$_i"
        missing=1
    fi
fi

# gh is never started either: it writes a device id into the home (~/.local/state/gh) at its first run
gh_found=''
if have gh; then gh_found=$(command -v gh); elif [ -x "$local_bin/gh" ]; then gh_found="$local_bin/gh"; fi
if [ -n "$gh_found" ]; then
    _real=$gh_found
    have readlink && _real=$(readlink -f "$gh_found" 2>/dev/null || printf '%s' "$gh_found")
    case $_real in
        */gh_[0-9]*_*/bin/gh) _ver=${_real%/bin/gh}; _ver=${_ver##*/gh_}; line ok "gh ${_ver%%_*} ($gh_found)" ;;
        *) line ok "gh $gh_found" ;;
    esac
elif [ -n "$gh_arch" ]; then
    line missing "gh (optional): the GitHub login and the PRs; gh $gh_version in your home, no sudo (below)"
    home_install "gh $gh_version" "$home/.local/share/gh" \
        "https://github.com/cli/cli/releases/download/v$gh_version/gh_${gh_version}_linux_$gh_arch.tar.gz" \
        "gh_${gh_version}_linux_$gh_arch.tar.gz" "$gh_sum" "gh_${gh_version}_linux_$gh_arch/bin/gh"
    need_fetch=yes
else
    line missing "gh (optional): the GitHub login and the PRs; your package manager's gh"
fi

if [ "$need_fetch" = yes ]; then
    if [ -z "$fetch" ]; then
        line missing "curl: the user-home downloads"; add_pkg curl; fetch=curl; missing=1
    fi
    have tar || { line missing "tar: the user-home archives"; add_pkg tar; missing=1; }
    have sha256sum || line warn "no sha256sum: check the archives' sha256 another way before extracting them"
fi

claude=''
if have claude; then claude=$(command -v claude)
elif [ -x "$local_bin/claude" ]; then claude="$local_bin/claude"
else
    # the desktop app's remote CLI: ~/.claude/remote/ccd-cli/<version>, the program itself or a folder holding claude,
    # named by the version alone (2.1.30) or with the build's hex id (2.1.345-0cb6427fc088); the newest version by
    # number (the newer file between two builds of one), never a name that is no version nor a file this user cannot run
    _best=''
    for _e in "$home"/.claude/remote/ccd-cli/*; do
        _n=${_e##*/}; _n=${_n#[vV]}
        case $_n in *-*)
            _h=${_n#*-}; _n=${_n%%-*}
            case $_h in ''|*[!0-9a-fA-F]*) continue ;; esac
            [ ${#_h} -ge 6 ] && [ ${#_h} -le 64 ] || continue ;;
        esac
        # 1 to 4 numbers of 9 digits at most, as install.ps1 reads them
        case $_n in ''|.*|*.|*..*|*[!0-9.]*|*.*.*.*.*|*[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]*) continue ;; esac
        if [ -d "$_e" ]; then _f=$_e/claude; else _f=$_e; fi
        [ -f "$_f" ] && [ -x "$_f" ] || continue
        if [ -z "$_best" ] || newer "$_n" "$_best" || { ! newer "$_best" "$_n" && [ "$_f" -nt "$claude" ]; }; then
            _best=$_n; claude=$_f
        fi
    done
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
    *) line warn "$local_bin is not on the PATH: most distributions' ~/.profile adds it at the next login once it exists"
       # the gestures below start pwsh and gh from there, in this shell (start.sh prints the same line)
       # shellcheck disable=SC2016  # printed as it is typed
       [ -z "$home_steps" ] || add_home 'export PATH="$HOME/.local/bin:$PATH"' ;;
esac

# the alerts pass's scheduler: a systemd user timer kept running by lingering, else the crontab
linger=''
if have loginctl; then
    _l=$(loginctl show-user "$user" --property=Linger 2>/dev/null || true)
    case $_l in Linger=yes) linger=yes ;; Linger=no) linger=no ;; esac
    # a user without a logind session (entered by su - or sudo -iu): systemd keeps its lingering as a file
    if [ -z "$linger" ] && [ -d "$root/run/systemd/system" ]; then
        if [ -e "$root/var/lib/systemd/linger/$user" ]; then linger=yes; else linger=no; fi
    fi
fi
# a restart that waits (Debian's and Ubuntu's mark, a kernel or a libc updated): later, it cuts the sessions held here
if [ -e "$root/var/run/reboot-required" ] || [ -e "$root/run/reboot-required" ]; then
    _why=''
    for _f in "$root/var/run/reboot-required.pkgs" "$root/run/reboot-required.pkgs"; do
        [ -r "$_f" ] || continue
        while read -r _p; do
            case " $_why " in *" $_p "*) ;; *) _why="${_why:+$_why }$_p" ;; esac
        done < "$_f"
        break
    done
    line warn "this machine waits for a restart${_why:+ ($_why)}: restart it before it holds sessions"
fi

# /tmp in memory: what fills it takes the machine's memory
if [ -r "$root/proc/mounts" ]; then
    _tmpfs=no
    while read -r _ _at _type _; do
        [ "$_at" = /tmp ] && { if [ "$_type" = tmpfs ]; then _tmpfs=yes; else _tmpfs=no; fi; }
    done < "$root/proc/mounts"
    _size=''
    if [ "$_tmpfs" = yes ] && have df; then
        # -P: one line per file system, its size in 1024-byte blocks second
        _size=$(df -Pk "$root/tmp" 2>/dev/null | { read -r _; read -r _ _k _; printf '%s' "${_k:-}"; })
        case $_size in ''|*[!0-9]*) _size='' ;; *) _size=", $((_size / 1024)) MB at most" ;; esac
    fi
    [ "$_tmpfs" = no ] || line warn "/tmp is in memory (tmpfs$_size): what fills it takes this machine's memory"
fi

scheduler=no
if [ "$kernel" = Darwin ]; then
    line warn "brain schedule has no macOS scheduler yet: the alerts pass is not scheduled here"
elif [ "$linger" = yes ]; then
    line ok "lingering on: the alerts pass's user timer runs while you are logged out"; scheduler=yes
elif [ "$linger" = no ]; then
    line todo "lingering off: in the root line (loginctl enable-linger)"
    root_extra="loginctl enable-linger $(shq "$user")"
elif have crontab; then
    line ok "crontab (no user systemd here: the alerts pass goes to the crontab)"; scheduler=yes
else
    _c=$(pkg cron)
    line missing "crontab (no user systemd here: the alerts pass needs a crontab)${_c:+; in the root line}"
    [ -n "$_c" ] && add_pkg "$_c"
fi

# ---------------------------------------------------------------- the root line and the home installs

root_line=''
if [ -n "$root_pkgs" ] || [ -n "$root_extra" ]; then
    _install=''
    if [ -n "$root_pkgs" ]; then
        case $pm in
            apt-get) _install="apt-get update && apt-get install -y $root_pkgs" ;;
            dnf|yum) _install="$pm install -y $root_pkgs" ;;
            zypper) _install="zypper --non-interactive install $root_pkgs" ;;
            apk) _install="apk add $root_pkgs" ;;
            pacman) _install="pacman -S --needed --noconfirm $root_pkgs" ;;
            brew) _install='' ;;
            *) _install='' ;;
        esac
    fi
    if [ -z "$_install" ] && [ -n "$root_pkgs" ] && [ "$pm" != brew ]; then
        echo
        echo "== 1. As root: no package manager known here =="
        # start.sh reads this line, and it may be pasted by mistake: no quote in it
        echo "install these packages with the package manager of your distribution: $root_pkgs"
    fi
    _cmd=$_install
    [ -n "$root_extra" ] && _cmd="${_cmd:+$_cmd && }$root_extra"
    if [ "$pm" = brew ] && [ -n "$root_pkgs" ]; then
        echo
        echo "== Homebrew (no sudo) =="
        echo "brew install $root_pkgs"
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
if [ -n "$home_steps" ]; then
    echo
    echo "== 2. In your home, no sudo: $home_names (each archive checked against its sha256 before it is extracted) =="
    printf '%s' "$home_steps"
fi

# ---------------------------------------------------------------- the owner's gestures

mark() { if [ "$1" = yes ]; then printf '[done]'; else printf '[todo]'; fi; }
n=0
gesture() { n=$((n + 1)); printf '\n%d. %s %s\n' "$n" "$1" "$2"; }
say() { printf '   %s\n' "$1"; }

echo
echo "== The owner's gestures, in order (yours: a password, a secret, an account or a change of ~/.claude) =="

# nothing to install, and yet what the lines below start is off this shell's PATH
case ":$PATH:$home_steps" in
    *":$local_bin:"*) ;;
    *:) case "$gh_found:$pwsh_found" in *"$local_bin"/*)
            echo "first, in this shell:"
            # shellcheck disable=SC2016  # printed as it is typed
            echo 'export PATH="$HOME/.local/bin:$PATH"' ;;
        esac ;;
esac

if [ -n "$root_pkgs$root_extra" ] && [ "$pm" != brew ]; then
    gesture '[todo]' "sudo: the root line above, once (system packages${root_extra:+, then the lingering of the alerts pass})"
else
    gesture '[done]' "sudo: nothing needs root here"
fi

# logged in: a token in the environment, or a host in gh's hosts.yml (read, never printed; the token itself may sit in
# the system's keyring, which only gh reads)
gh_ok=no
gh_hosts="${XDG_CONFIG_HOME:-$HOME/.config}/gh/hosts.yml"
if [ -n "${GH_TOKEN:-}${GITHUB_TOKEN:-}" ]; then gh_ok=yes
elif [ -r "$gh_hosts" ] && grep -q '^[^[:space:]#][^:]*:' "$gh_hosts"; then gh_ok=yes; fi
gesture "$(mark $gh_ok)" "the GitHub login (a secret: typed by you, never stored by this script)"
if [ "$gh_ok" = no ]; then
    say "on your own PC:             gh auth login && gh auth setup-git"
    say "on a server or a container: a fine-grained token limited to this machine's repos, with an expiry, created by you"
    say "                            on github.com, Contents, Pull requests and Commit statuses read and write; then, in bash,"
    say "                            the line below: paste the token when it asks (nothing shows),"
    say "                            Enter; it asks again until it gets such a token, then says which login is in place"
    # the same line as brain launch's (launch.py TYPE_TOKEN, which says why; a test compares them)
    cat <<'EOF'
   (unset GH_TOKEN GITHUB_TOKEN; export GH_HOST=github.com; trap "stty echo" EXIT; trap "" TSTP; stty -echo; while :; do printf "GitHub token, github_pat_... (nothing shows): "; read -rs T || exit; echo; case $T in github_pat_*) break;; esac; done; printf %s "$T" | gh auth login --with-token && gh auth setup-git || echo "not done: see above"; case $(gh api -i user) in *X-Oauth-Scopes*) echo "login: the WHOLE account";; HTTP/?.?" 200"*) echo "login: a fine-grained token";; *) echo "login: not known";; esac)
EOF
fi

installed=no
if have brain || [ -x "$home/.brain/venv/bin/brain" ]; then installed=yes; fi
_inst="pwsh -NoProfile -File $(shq "$engine_dir/packages/brain/installer/install.ps1")"
[ -n "$personal" ] && _inst="$_inst -Personal $(shq "$personal")"
_inst="$_inst$claude_flag"
gesture "$(mark $installed)" "the installer: a plan, read, then -Apply (it changes ~/.claude)"
if [ -n "${BRAIN_MACHINE:-}" ]; then
    say "BRAIN_MACHINE is set: the ledgers carry it"
elif [ -n "$machine" ]; then
    say "first, name the machine before its first ledger line, in $login_name (what a login shell reads):"
    # a new line first: the file's last one may not end with one
    say "printf '\\n%s\\n' $(shq "export BRAIN_MACHINE=$machine") >> $(shq "$login_file") && . $(shq "$login_file")"
else
    say "first, name the machine before its first ledger line: the host name is not a plain name here;"
    say "run this again with --machine and the name you choose (letters, digits, '.', '_', '-')"
fi
if [ -n "$personal" ] && [ ! -d "$personal" ]; then
    say "your brain, once the GitHub login is done: clone your brain's repo into $(shq "$personal") (gh repo clone OWNER/REPO $(shq "$personal"))"
fi
if [ ! -f "$engine_dir/packages/brain/installer/install.ps1" ]; then
    say "the engine at its tag (docs/install.md, Linux 2):"
    # not clone --branch: of a signed tag, git then warns that it « is not a commit », just before the tag is proven
    # and a clone already there is kept: after a tag mistyped, the same line with the right one ends the job
    say "{ [ -d $(shq "$engine_dir/.git") ] || git clone -n $engine_repo $(shq "$engine_dir"); } && git -C $(shq "$engine_dir") checkout -q $(shq "$tag")"
fi
if [ -n "$personal" ]; then
    say "its tag verified against your brain's keys:"
    # as start.sh's signed(): the tag object names TAG itself, and only ssh-keygen's own line is an answer (verify-tag
    # also ends with 0 for an OpenPGP or X.509 signature that the machine's keyring knows)
    _ref=$(shq "refs/tags/$tag"); _git="git -C $(shq "$engine_dir")"
    say "$_git cat-file tag $_ref | grep -qxF $(shq "tag $tag") && $_git -c gpg.ssh.allowedSignersFile=$(shq "$personal/allowed_signers") -c gpg.ssh.program=ssh-keygen verify-tag --raw $_ref 2>&1 | grep '^Good \"git\" signature for ' || echo 'NOT verified (another signature or none, or no ssh-keygen here): stop here'"
fi
say "the plan, to read; then the same with -Apply, yours; then a login shell, which puts ~/.local/bin on the PATH:"
say "$_inst"
say "$_inst -Apply"
say "exec bash -l"
say "brain --version"

git_ok=no
if have git && [ -n "$(git config --global user.name 2>/dev/null)" ] && [ -n "$(git config --global user.email 2>/dev/null)" ]; then
    git_ok=yes
fi
gesture "$(mark $git_ok)" "git's identity (your name on the commits)"
if [ "$git_ok" = no ]; then
    say "one line, in bash, which asks for both:"
    # the same line as brain launch's (launch.py TYPE_NAME; a test compares them)
    cat <<'EOF'
   (printf "Your name on the commits (Enter keeps the one set): "; read -r N; printf "Your e-mail on them (the same): "; read -r E; printf "Write [%s] [%s]? y, then Enter: " "$N" "$E"; read -r Y; if [ "$Y" = y ]; then [ -z "$N" ] || git config --global user.name "$N"; [ -z "$E" ] || git config --global user.email "$E"; fi; echo; git config --global user.name && git config --global user.email || echo "not done: git needs both")
EOF
fi

gesture '[todo]' "the seat: this machine, its harness and the account it works on (brain seat says whether one is declared)"
say "the plan, then the same with --apply in your own terminal; an alias of yours for the"
say "account in place of @ACCOUNT, the @ included (never an e-mail; as printed, it is refused):"
say "brain seat set @ACCOUNT --default"
say "brain seat set @ACCOUNT --default --apply"

topic=no
if [ -n "${BRAIN_NTFY_TOPIC:-}" ]; then topic=yes
elif [ -r "$login_file" ] && grep -q '^[[:space:]]*export[[:space:]]\{1,\}BRAIN_NTFY_TOPIC=.' "$login_file"; then topic=yes; fi
armed=no
[ "$topic" = yes ] && [ "$scheduler" = yes ] && armed=yes
gesture "$(mark $armed)" "arming the alerts pass (the one schedule every machine gets)"
if [ "$linger" = no ]; then say "lingering: in the root line of gesture 1"
elif [ "$scheduler" = no ] && [ "$kernel" != Darwin ]; then say "a scheduler: the crontab, in the root line of gesture 1"; fi
if [ "$topic" = no ]; then
    say "the notification topic, a key: add the line export BRAIN_NTFY_TOPIC= to $login_name yourself, your topic after the ="
fi
say "then the installer's -Apply again installs the schedule; brain schedule list shows it"

echo
echo "then     stage 2, once the engine is installed: brain launch says which of these are left (docs/launch.md)"
if [ "$missing" = 0 ]; then
    echo "ready    nothing required is missing; the gestures above are left"
else
    echo "missing  a required tool: the root line and the home installs above, then run this again"
fi
exit "$missing"
