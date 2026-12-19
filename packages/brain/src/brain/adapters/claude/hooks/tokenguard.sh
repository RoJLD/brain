#!/usr/bin/env bash
# PreToolUse (Read, Grep): the owner guard's check token (brain/tokenguard.py): a Read
# or a Grep that reaches the machine's IPC token file (<BRAIN_HOME>/ipc/token, or $BRAIN_IPC_TOKEN_FILE) is refused,
# one JSON line on stdout, as guard.sh prints it (hooks/guard.py read). Shell calls and edits are guard.sh's.
# Opt-in: brain render --target claude (brain sync) registers it in hooks.json only when config.json
# guards.refuse_token_read is true (brain.render.OPTIONAL_HOOKS); off, no Read or Grep pays its cost. A locked floor's
# managed hooks leave it out (brain.floorlock: its PreToolUse hooks are floorhook.HOOKS).
# Fast path in bash builtins: whatever the full check refuses starts Python (tests/test_tokenguard.py compares the two),
# an ordinary call starts none. A call starts it when its JSON names ipc, token, the brain's home (.brain, or
# BRAIN_HOME's folder) or the file BRAIN_IPC_TOKEN_FILE names; when its path (a Grep without one: its cwd) is the
# token's file or a folder the full check refuses, as the file system resolves it (token_at); when the path is a link;
# or when it is spelled in a way only Python reads as the full check does (odd). It always exits 0: an error lets the
# call through (the check is advisory: docs/guards.md, « The machine's token »).
{ . "${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/common.sh" || { selftime_bash() { :; }; brain_python() { return 1; }; }; } 2>/dev/null  # brain_t0, selftime_bash, brain_python

# The spellings Windows reads and bash's file tests do not, or not alike: ~name, a device path (\\?\C:\x), an admin
# share (\\host\C$\x), a drive's relative path (C:x), a stream (x:name), a segment that ends in a
# space, or in a dot but . and ..
odd='^~[^\\/]|^[\\/]{2}[?.][\\/]|[\\/][A-Za-z]\$([\\/]|$)|^[A-Za-z]:([^\\/]|$)|^..[^:]*:'
odd+='| ([\\/]|$)|([^\\/.]|\.\.)\.+([\\/]|$)'

# token_at PATH HOME FILE: whether PATH (no separator at its end) is the token's file (HOME/ipc/token, or FILE,
# $BRAIN_IPC_TOKEN_FILE's), its folder, or a folder of HOME that may hold it (0). test -ef compares what the file system
# finds: a junction, a symbolic link, an 8.3 name, a dot segment or a doubled separator hides nothing.
token_at() {
  local d was=$PWD
  [ "$1/" -ef "$2" ] || [ "$1/" -ef "$2/ipc" ] || [ "$1" -ef "$2/ipc/token" ] && return 0
  if [ -n "$3" ]; then
    d=$3
    [[ $d == *[\\/]* ]] || d=./$d
    [ "$1" -ef "$d" ] || [ "$1/" -ef "${d%[\\/]*}/" ] && return 0
  else
    [ -L "$2/ipc" ] || [ -L "$2/ipc/token" ] || return 1
  fi
  # FILE, or what a linked HOME/ipc names, may be anywhere in HOME: any folder of HOME goes to Python, found from where
  # PATH really is
  [ -d "$1" ] || return 1
  cd -P -- "$1" 2>/dev/null || return 0
  d=$PWD
  cd -- "$was" 2>/dev/null
  until [ "$d/" -ef "$2" ]; do
    [[ $d == */* ]] || return 1
    d=${d%/*}
  done
}

# reads_token JSON: whether the Read or Grep call may reach the token (0) or surely not (1).
reads_token() {
  local str='[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"' grep='"tool_name"[[:space:]]*:[[:space:]]*"Grep"'
  local home="${BRAIN_HOME:-${USERPROFILE:-$HOME}/.brain}"
  local tok=${BRAIN_IPC_TOKEN_FILE:-} user=${USERPROFILE:-$HOME} key=file_path re name p= d= given
  tok=${tok#"${tok%%[![:space:]]*}"}; tok=${tok%"${tok##*[![:space:]]}"}; tok=${tok%[\\/]}
  name=${home%[\\/]}; name=${name##*[\\/]}; given=${tok##*[\\/]}
  shopt -s nocasematch
  case "$1" in *ipc*|*token*|*.brain*) shopt -u nocasematch; return 0 ;; esac
  if [[ -n $name && $1 =~ [\\/]"$name"([\\/\"]|$) ]] || [[ -n $given && $1 == *"$given"* ]]; then
    shopt -u nocasematch; return 0
  fi
  shopt -u nocasematch
  [[ $1 =~ $grep ]] && key=path
  re="\"$key\"$str"; [[ $1 =~ $re ]] && p=${BASH_REMATCH[1]}
  re="\"cwd\"$str"; [[ $1 =~ $re ]] && d=${BASH_REMATCH[1]}
  [[ -n $p || $key == path ]] || return 1  # a Read without a path
  [ -n "$d" ] || return 0                  # no cwd in the call: Python takes its own
  [[ ${p//\\\\/}${d//\\\\/} == *\\* ]] && return 0  # a JSON escape other than \\ (\u00e9): Python reads it
  p=${p//\\\\/\\}; d=${d//\\\\/\\}; given=$p
  [[ $OSTYPE == @(msys|cygwin)* && $d != [A-Za-z]:* && $d != [\\/][\\/]* ]] && return 0  # Windows, no drive
  case $p in
    '') p=$d ;;
    '~'|'~'[\\/]*) p=$user${p:1} ;;
    '~'*|[\\/][\\/]*|[A-Za-z]:*) ;;
    [\\/]*)  # on Windows (the cwd has a drive): that drive's, or WSL's /mnt/c
      if [[ $d == [A-Za-z]:* ]]; then
        if [[ $p =~ ^/mnt/([A-Za-z])(/.*)?$ ]]; then p=${BASH_REMATCH[1]}:${BASH_REMATCH[2]:-/}; else p=${d:0:2}$p; fi
      fi ;;
    *) p=$d/$p ;;
  esac
  [[ $p =~ $odd ]] && return 0
  while [[ $p == *[\\/] || $p == *[\\/]. ]]; do p=${p%.}; p=${p%[\\/]}; done  # x/ and x/. are x, a file too
  # x/..: bash asks that x be a folder and, outside Windows, follows x when it is a link; Python drops both
  [[ $p == *[\\/].. || ($p == *..* && $p != [A-Za-z]:*) ]] && return 0
  [ -n "$given" ] && [ -L "$p" ] && return 0
  [[ $home == '~'[\\/]* ]] && home=$user${home:1}
  [[ $tok == '~'[\\/]* ]] && tok=$user${tok:1}
  token_at "$p" "$home" "$tok"
}

[ "${BASH_SOURCE[0]}" = "$0" ] || return 0
root="${CLAUDE_PLUGIN_ROOT:-${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/..}"
IFS= read -r -d '' input  # the hook's JSON, without $(cat)'s fork
reads_token "$input" || { selftime_bash "hook tokenguard [bash]"; exit 0; }
home="${BRAIN_HOME:-${USERPROFILE:-$HOME}/.brain}"
brain_python "${BRAIN_PYTHON:-}" "$home/venv/Scripts/python.exe" "$home/venv/bin/python" python3 python && BRAIN_HOOK_T0=$brain_t0 "$brain_py" -X utf8 -I "$root/hooks/guard.py" read <<<"$input" 2>/dev/null
exit 0
