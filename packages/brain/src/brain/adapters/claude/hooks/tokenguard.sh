#!/usr/bin/env bash
# PreToolUse (Read, Grep): the owner guard's check token (brain/tokenguard.py): a Read
# or a Grep that reaches the machine's IPC token file (<BRAIN_HOME>/ipc/token, or $BRAIN_IPC_TOKEN_FILE) is refused,
# one JSON line on stdout, as guard.sh prints it (hooks/guard.py read). Shell calls and edits are guard.sh's.
# Opt-in: brain render --target claude (brain sync) registers it in hooks.json only when config.json
# guards.refuse_token_read is true (brain.render.OPTIONAL_HOOKS); off, no Read or Grep pays its cost. A locked floor's
# managed hooks leave it out (brain.floorlock: its PreToolUse hooks are floorhook.HOOKS).
# Fast path in bash builtins: Python starts when the call's JSON names ipc, token, the brain's home (.brain, or
# BRAIN_HOME's folder) or the file BRAIN_IPC_TOKEN_FILE names; when its path, or its working folder, is the token's
# file, its folder, the home or a folder between them by any other spelling (an 8.3 name, a link, a junction, a dot
# segment, a doubled separator: bash's -ef compares the files themselves); and when bash cannot read the path as
# Python would. Any other Read or Grep starts none. It always exits 0: an error lets the call through (the check is
# advisory: docs/guards.md, « The machine's token »).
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

# call_path JSON: sets at to the absolute path the call reads (a relative one from the call's cwd, the cwd when it
# gives none), without a trailing separator or dot segment; 1 when Python may read it as bash does not.
call_path() {
  local path='"(file_path|path)"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"' cwd='"cwd"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"'
  local p="" d="" mnt='^/mnt/([A-Za-z])(/.*)?$' share='^\\.*\\[A-Za-z][$](\\|$)' odd='(^|/)[.][.](/|$)'
  [[ $1 =~ $path ]] && p=${BASH_REMATCH[2]}
  [[ $1 =~ $cwd ]] && d=${BASH_REMATCH[1]}
  d=${d:-.}                                      # no cwd: this process's, as guard.py
  [[ ${p//\\\\/} == *\\* ]] && return 1          # a JSON escape other than a backslash's (\u00e9, \")
  p=${p//\\\\/\\}
  if [ "$sep" != / ] && [[ $p =~ $mnt ]]; then p="${BASH_REMATCH[1]}:${BASH_REMATCH[2]:-/}"; fi
  user_path "$p" || return 1
  p=$at
  if [ "$sep" != / ]; then
    # a name's trailing dots and spaces, which Windows drops (but . and ..)
    odd='(^|\\)([^\\]*[^\\. ][. ]+|[. ]*[ ][. ]*|[.][.][.]+)(\\|$)'
    [[ $p == '\\'[?.]'\'* || $p =~ $share || ${p:2} == *:* ]] && return 1   # a device path, an admin share, a stream
    case "$p" in '\\'*|[A-Za-z]:'\'*) d="" ;; [A-Za-z]:*) return 1 ;; esac
  elif [[ $p == /* ]]; then
    d=""
  fi
  if [ -n "$d" ]; then
    [[ ${d//\\\\/} == *\\* ]] && return 1
    d=${d//\\\\/\\}
    if [ "$sep" != / ]; then
      d=${d//\//"$sep"}
      [[ $p == '\'* ]] && { [[ $d == [A-Za-z]:* ]] || return 1; d=${d:0:2}; }   # \x: on the cwd's drive
    fi
    case "$p" in "") p=$d ;; "$sep"*) p=$d$p ;; *) p=$d$sep$p ;; esac
  fi
  [[ $p =~ $odd ]] && return 1
  while [[ $p == *"$sep" || $p == *"$sep." ]]; do p=${p%.}; p=${p%"$sep"}; done
  case "$p" in "") p=$sep ;; [A-Za-z]:) p=$p$sep ;; esac
  at=$p
}

# is_token PATH: whether PATH is the token's file, its folder, the brain's home or a folder of the home that holds the
# file, as the file system resolves them (0); a link to a file not there yet may be.
is_token() {
  local at home file key="" up hit=""
  if [ -n "${BRAIN_HOME:-}" ]; then user_path "$BRAIN_HOME" || return 0; else user_path "~/.brain"; fi
  home=$at file=$at${sep}ipc${sep}token
  key=${BRAIN_IPC_TOKEN_FILE:-}
  key=${key#"${key%%[![:space:]]*}"}; key=${key%"${key##*[![:space:]]}"}
  if [ -n "$key" ]; then
    user_path "$key" || return 0
    key=$at
    while [[ $key == ?*"$sep" ]]; do key=${key%"$sep"}; done
    [[ $key == *"$sep"* ]] || key=.$sep$key
  fi
  if [ ! -d "$1" ]; then
    [ -L "$1" ] && [ ! -e "$1" ] && return 0
    [ "$1" -ef "$file" ] || { [ -n "$key" ] && [ "$1" -ef "$key" ]; }
    return
  fi
  [ "$1" -ef "$home" ] || [ "$1" -ef "$home${sep}ipc" ] && return 0
  # the token a link: the folder it leads to may be any (bash reads no link's target without a fork)
  [ -L "$home${sep}ipc" ] || [ -L "$file" ] || { [ -n "$key" ] && [ -L "$key" ]; } && return 0
  [ -n "$key" ] || return 1
  up=${key%"$sep"*}
  [ "$1" -ef "$up$sep" ] && return 0
  while [[ $up == *"$sep"* ]]; do   # above the file's folder: the token's only inside the home
    up=${up%"$sep"*}
    [ "$1" -ef "$up$sep" ] && hit=1
    [ -n "$hit" ] && [ "$up$sep" -ef "$home" ] && return 0
  done
  return 1
}

# reads_token JSON: whether the Read or Grep call may reach the token (0) or surely not (1).
reads_token() {
  local home=${BRAIN_HOME:-} tok=${BRAIN_IPC_TOKEN_FILE:-} at="" sep=/
  home=${home%[\\/]}; home=${home##*[\\/]}; tok=${tok%[\\/]}; tok=${tok##*[\\/]}
  shopt -s nocasematch
  case "$1" in *ipc*|*token*|*.brain*) shopt -u nocasematch; return 0 ;; esac
  if [[ -n $home && $1 =~ [\\/]"$home"([\\/\"]|$) ]] || [[ -n $tok && $1 == *"$tok"* ]]; then
    shopt -u nocasematch; return 0
  fi
  shopt -u nocasematch
  case "${OSTYPE:-}" in msys*|cygwin*|win32) sep='\' ;; esac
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
