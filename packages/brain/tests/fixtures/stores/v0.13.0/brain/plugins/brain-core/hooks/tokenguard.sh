#!/usr/bin/env bash
# PreToolUse (Read, Grep): the owner guard's check token (brain/tokenguard.py): a Read
# or a Grep that reaches the machine's IPC token file (<BRAIN_HOME>/ipc/token, or $BRAIN_IPC_TOKEN_FILE) is refused,
# one JSON line on stdout, as guard.sh prints it (hooks/guard.py read). Shell calls and edits are guard.sh's.
# Opt-in: brain render --target claude (brain sync) registers it in hooks.json only when config.json
# guards.refuse_token_read is true (brain.render.OPTIONAL_HOOKS); off, no Read or Grep pays its cost. A locked floor's
# managed hooks leave it out (brain.floorlock: its PreToolUse hooks are floorhook.HOOKS).
# Fast path in bash builtins: Python starts when the call's JSON names ipc, token, the brain's home (.brain, or
# BRAIN_HOME's folder) or the file BRAIN_IPC_TOKEN_FILE names; when its path (trimmed, as Claude Code opens it; on
# Windows /c/x the drive C:), or its working folder, is the token's
# file, its folder or the home by any other spelling (an 8.3 name, a link, a junction, a dot segment, a doubled
# separator: bash's -ef compares the files themselves) or a link that leads nowhere yet; when it is any folder of the
# home, looked for from where it really is, and the token's file may be deeper there (BRAIN_IPC_TOKEN_FILE is set, or
# the ipc folder or its token is itself a link), or a folder of the home above that file (compared with -ef: a mapped
# drive); when it is any folder, on Windows, and the token's file is a link, or the ipc folder one that Git Bash does
# not see lead into the home; and when bash may not read the path as Python would.
# Any other Read or Grep starts none. It always exits 0: an error lets the call through (the check is advisory:
# docs/guards.md, « The machine's token »).
{ . "${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/common.sh" || { selftime_bash() { :; }; brain_python() { return 1; }; }; } 2>/dev/null  # brain_t0, selftime_bash, brain_python

# user_path PATH: sets at to PATH as Python's expanduser reads it, with sep as its one separator (on Windows a junction
# written with slashes is not followed by Git Bash's -ef, one written with backslashes is); 1 for another user's ~name.
user_path() {
  local user=$HOME
  at=$1
  if [ "$sep" != / ]; then at=${at//\//"$sep"}; user=${USERPROFILE:-$HOME}; fi
  case "$at" in "~"|"~$sep"*) at=$user${at:1} ;; "~"*) return 1 ;; esac
  return 0
}

# plain_path PATH: whether bash and Python read PATH alike. Not, on Windows: a device path, an admin share, a : after
# the drive (a stream), a name whose trailing dots or spaces Windows drops. Not, elsewhere: a .. (after a link, bash
# and Python go up from different folders), a Windows path (an OSTYPE the hook inherited).
plain_path() {
  local share='^\\.*\\[A-Za-z][$](\\|$)' odd='(^|\\)([^\\]*[^\\. ][. ]+|[. ]*[ ][. ]*|[.][.][.]+)(\\|$)'
  if [ "$sep" = / ]; then
    odd='(^|/)[.][.](/|$)|^[A-Za-z]:[\\/]'
    [[ ! $1 =~ $odd ]]
  else
    [[ $1 != '\\'[?.]'\'* && ${1:2} != *:* && ! $1 =~ $share && ! $1 =~ $odd ]]
  fi
}

# trim_path: at without its trailing separators and . segments.
trim_path() {
  while [[ $at == *"$sep" || $at == *"$sep." ]]; do at=${at%.}; at=${at%"$sep"}; done
  case "$at" in "") at=$sep ;; [A-Za-z]:) [ "$sep" = / ] || at=$at$sep ;; esac
}

# env_path VALUE: sets at to the path a variable gives the Python this hook starts; 1 when bash cannot say it. On
# Windows Git Bash rewrites /c/x to C:/x for that Python, and /x to a folder of its own.
env_path() {
  local v=$1 drive='^/([A-Za-z])(/.*)?$'
  if [ "$sep" != / ]; then
    [[ $v =~ $drive ]] && v="${BASH_REMATCH[1]}:${BASH_REMATCH[2]:-/}"
    case "$v" in //*|'\\'*) ;; /*|'\'*) return 1 ;; esac
  fi
  user_path "$v" && plain_path "$at" && trim_path
}

# edge_space PATH: whether PATH starts or ends with a space outside ASCII that the full check trims (guards.TOOL_TRIM:
# U+00A0, U+1680, U+2000 to U+200A, U+2028, U+2029, U+202F, U+205F, U+3000, U+FEFF), as UTF-8 in the hook's
# JSON; bytes against bytes, in any locale. call_path asks only for a path that starts or ends outside ASCII.
edge_space() {
  case "$1" in
    $'\xc2\xa0'*|$'\xe1\x9a\x80'*|$'\xe2\x80\x80'*|$'\xe2\x80\x81'*|$'\xe2\x80\x82'*|$'\xe2\x80\x83'*|\
$'\xe2\x80\x84'*|$'\xe2\x80\x85'*|$'\xe2\x80\x86'*|$'\xe2\x80\x87'*|$'\xe2\x80\x88'*|$'\xe2\x80\x89'*|$'\xe2\x80\x8a'*|\
$'\xe2\x80\xa8'*|$'\xe2\x80\xa9'*|$'\xe2\x80\xaf'*|$'\xe2\x81\x9f'*|$'\xe3\x80\x80'*|$'\xef\xbb\xbf'*) return 0 ;;
    *$'\xc2\xa0'|*$'\xe1\x9a\x80'|*$'\xe2\x80\x80'|*$'\xe2\x80\x81'|*$'\xe2\x80\x82'|*$'\xe2\x80\x83'|\
*$'\xe2\x80\x84'|*$'\xe2\x80\x85'|*$'\xe2\x80\x86'|*$'\xe2\x80\x87'|*$'\xe2\x80\x88'|*$'\xe2\x80\x89'|*$'\xe2\x80\x8a'|\
*$'\xe2\x80\xa8'|*$'\xe2\x80\xa9'|*$'\xe2\x80\xaf'|*$'\xe2\x81\x9f'|*$'\xe3\x80\x80'|*$'\xef\xbb\xbf') return 0 ;;
  esac
  return 1
}

# call_path JSON: sets at to the absolute path the call reads as Claude Code opens it (trimmed; a relative one from the
# call's cwd, the cwd when it gives none; on Windows /c/x and /mnt/c/x the drive C:), without a trailing separator or
# dot segment; 1 when Python may read it as bash does not.
call_path() {
  local path='"(file_path|path)"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"' cwd='"cwd"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"'
  local p="" d="" mnt='^/[Mm][Nn][Tt]/([A-Za-z])(/.*)?$' drive='^/([A-Za-z])(/.*)$'   # a lone /c is \c (measured)
  [[ $1 =~ $path ]] && p=${BASH_REMATCH[2]}
  [[ $1 =~ $cwd ]] && d=${BASH_REMATCH[1]}
  d=${d:-.}                                      # no cwd: this process's, as guard.py
  [ $((${#p} + ${#d})) -gt 1024 ] && return 1    # no path is that long: its reading would spend the hook's time
  [[ ${p//\\\\/} == *\\* ]] && return 1          # a JSON escape other than a backslash's (\u00e9, \t, \")
  p=${p//\\\\/\\}
  p=${p#"${p%%[! ]*}"}; p=${p%"${p##*[! ]}"}     # Claude Code trims a tool's path (guards.TOOL_TRIM); \t is an escape
  case "$p" in [![:ascii:]]*|*[![:ascii:]]) edge_space "$p" && return 1 ;; esac
  if [ "$sep" != / ]; then
    if [[ $p =~ $mnt || $p =~ $drive ]]; then p="${BASH_REMATCH[1]}:${BASH_REMATCH[2]:-/}"; fi
    [[ $p == '~\'* ]] && return 1                # a name ~ in the cwd for Claude Code, the user's folder for user_path
  fi
  user_path "$p" && plain_path "$at" || return 1
  p=$at
  if [ "$sep" != / ]; then
    case "$p" in '\\'*|[A-Za-z]:'\'*) d="" ;; [A-Za-z]:*) return 1 ;; esac
  elif [[ $p == /* ]]; then
    d=""
  fi
  if [ -n "$d" ]; then
    [[ ${d//\\\\/} == *\\* ]] && return 1
    d=${d//\\\\/\\}
    if [ "$sep" != / ]; then
      [[ $d =~ $drive ]] && d="${BASH_REMATCH[1]}:${BASH_REMATCH[2]:-/}"   # Claude Code sends none: Python's reading
      case "$d" in '\\'*|//*) ;; [\\/]*) return 1 ;; esac                   # a folder of Git Bash's own: Python's
      d=${d//\//"$sep"}
      [[ $p == '\'* ]] && { [[ $d == [A-Za-z]:* ]] || return 1; d=${d:0:2}; }   # \x: on the cwd's drive
    fi
    case "$p" in "") p=$d ;; "$sep"*) p=$d$p ;; *) p=$d$sep$p ;; esac
    plain_path "$p" || return 1
  fi
  at=$p
  trim_path
}

# real_folder FOLDER: sets at to where FOLDER really is, / its separator; 1 when it cannot be entered. Git Bash's cd -P
# keeps a junction made with the volume's name and a drive mapped to a folder as they are: -ef alone sees through them.
real_folder() {
  local was=$PWD
  { CDPATH='' cd -P -- "$1" && at=${PWD%/} && cd -- "$was"; } &>/dev/null
}

# holds PATH FOLDER SEP: whether PATH is FOLDER or a folder above it, in the home (is_token's, 0) or not (1); 2 when
# FOLDER is not in the home, by its text (SEP its separator).
holds() {
  local up=$2 top
  until [ "$up$3" -ef "$home" ]; do
    [[ $up == *"$3"* ]] || return 2
    up=${up%"$3"*}
  done
  top=$up up=$2
  until [ "$1" -ef "$up$3" ]; do
    [ "$up" = "$top" ] && return 1
    up=${up%"$3"*}
  done
}

# is_token PATH: whether PATH is the token's file, its folder, the brain's home or a folder of the home that may hold
# the file, as the file system resolves them (0); a link to a file not there yet may be.
is_token() {
  local at home file key="" whole='^(/|\\\\|[A-Za-z]:\\)'
  env_path "${BRAIN_HOME:-${USERPROFILE:-$HOME}/.brain}" || return 0
  home=$at file=$at${sep}ipc${sep}token
  key=${BRAIN_IPC_TOKEN_FILE:-}
  key=${key#"${key%%[![:space:]]*}"}; key=${key%"${key##*[![:space:]]}"}
  if [ -n "$key" ]; then env_path "$key" || return 0; key=$at; fi
  if [ ! -d "$1" ]; then
    # nothing there for bash: a link's target not there yet, or a file\x\.. (Windows folds it as text, to the file)
    [ ! -e "$1" ] && { [ -L "$1" ] || [[ $1 == *"$sep.."* ]]; } && return 0
    [ "$1" -ef "$file" ] || { [ -n "$key" ] && [ "$1" -ef "$key" ]; }
    return
  fi
  [ "$1" -ef "$home" ] || [ "$1" -ef "$home${sep}ipc" ] && return 0
  [ -n "$key" ] || [ -L "$home${sep}ipc" ] || [ -L "$file" ] || return 1
  if [ -n "$key" ]; then
    [[ $key =~ $whole ]] || return 0   # a relative key: its folder is not in its text
    at=${key%"$sep"*}
    [ "$1" -ef "$at$sep" ] || holds "$1" "$at" "$sep" && return 0
  fi
  if [ "$sep" != / ]; then
    # real_folder may not tell where PATH is, so PATH is also compared with the folders above the file's real one;
    # where the file itself is a link, bash cannot read what it leads to without a fork
    [ -L "$file" ] || [ -L "$key" ] && return 0
    if [ -n "$key" ] && [ -d "$at$sep" ]; then
      real_folder "$at$sep" || return 0
      holds "$1" "$at" / && return 0
    fi
    if [ -L "$home${sep}ipc" ]; then
      real_folder "$home${sep}ipc" || return 0
      holds "$1" "$at" /
      [ $? = 1 ] || return 0   # 2: the link leads out of the home, or in it by a name Git Bash keeps
    fi
  fi
  # the file may be deeper in the home, through a link anywhere in its path: any folder of the home may hold it, the
  # home looked for from where PATH really is, up
  real_folder "$1" || return 0
  holds "$at/" "$at" /
  [ $? != 2 ]
}

# reads_token JSON: whether the Read or Grep call may reach the token (0) or surely not (1).
reads_token() {
  local home=${BRAIN_HOME:-} tok=${BRAIN_IPC_TOKEN_FILE:-} at="" sep=/
  # on Windows Git Bash reads a file's name in the locale's charset, and the hook's JSON is UTF-8
  case "${OSTYPE:-}" in msys*|cygwin*|win32) sep='\'; local LC_ALL=C.UTF-8 ;; esac
  home=${home%[\\/]}; home=${home##*[\\/]}; tok=${tok%[\\/]}; tok=${tok##*[\\/]}
  shopt -s nocasematch
  case "$1" in *ipc*|*token*|*.brain*) shopt -u nocasematch; return 0 ;; esac
  if [[ -n $home && $1 =~ [\\/]"$home"([\\/\"]|$) ]] || [[ -n $tok && $1 == *"$tok"* ]]; then
    shopt -u nocasematch; return 0
  fi
  shopt -u nocasematch
  call_path "$1" || return 0
  is_token "$at"
}

[ "${BASH_SOURCE[0]}" = "$0" ] || return 0
root="${CLAUDE_PLUGIN_ROOT:-${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/..}"
IFS= read -r -d '' input  # the hook's JSON, without $(cat)'s fork
reads_token "$input" || { selftime_bash "hook tokenguard [bash]"; exit 0; }
home="${BRAIN_HOME:-${USERPROFILE:-$HOME}/.brain}"
brain_python "${BRAIN_PYTHON:-}" "$home/venv/Scripts/python.exe" "$home/venv/bin/python" python3 python && BRAIN_HOOK_T0=$brain_t0 "$brain_py" -X utf8 -I "$root/hooks/guard.py" read <<<"$input" 2>/dev/null
exit 0
