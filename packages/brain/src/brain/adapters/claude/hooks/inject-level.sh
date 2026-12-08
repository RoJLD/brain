#!/usr/bin/env bash
# Print one level of the compiled content as hook context (brain.compiled, wi-brain-compiled-content): $1 the event
# (SessionStart), $2 the level, machine (this machine's own rules file and its dated facts) or project (the
# project-on-machine file of the session's project). One hook per level, so Claude Code's cut of a hook's text at
# 10,000 characters never reaches another level's text; each file is already within its cap and the session's total
# (the job, brain rules compile, held the preferences out). It reads <BRAIN_HOME>/compiled/<project>/<level>.txt only, in bash
# builtins (no network: offline, the last compiled state), and prints nothing when the file is missing or empty. Registered
# only when config.json compiled.on is true (brain.render.OPTIONAL_HOOKS); it checks the key itself too (brain_config
# and floor_setting's awk, the two processes it starts, only once the stamp is there), so turned off it prints nothing
# at once, before any re-render.
set -euo pipefail
{ . "${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/common.sh" || { selftime_bash() { :; }; compiled_pick() { compiled_dir=; }; brain_config() { :; }; floor_setting() { :; }; }; } 2>/dev/null  # brain_t0, selftime_bash, compiled_pick, brain_config, floor_setting

event="${1:-SessionStart}"
level="${2:-}"
home="${BRAIN_HOME:-${USERPROFILE:-$HOME}/.brain}"
case $level in machine|project) ;; *) exit 0 ;; esac
[ -f "$home/compiled/stamp" ] || exit 0
# compiled.on itself, as inject-rules.sh reads it: turned off, nothing is printed at once (before any re-render)
config=$(brain_config "${CLAUDE_PLUGIN_ROOT:-${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/..}")
[ -n "$config" ] && [ -n "$(floor_setting "$config" on compiled)" ] || exit 0
# the event's JSON (its "cwd" picks the project), from a pipe or a file (never a terminal), 2 s at most
payload=
if [ ! -t 0 ]; then IFS= read -r -d '' -t 2 payload || :; fi
compiled_pick "$home/compiled" "$payload"
[ -n "$compiled_dir" ] && [ -s "$compiled_dir/$level.txt" ] || exit 0

# the file's text (NUL bytes dropped), then a JSON string: CR dropped, tabs made spaces, \ and " escaped, newlines \n
text= part=
{ while IFS= read -r -d '' part; do text+=$part; done; text+=$part; } < "$compiled_dir/$level.txt" 2>/dev/null || :
text=${text//$'\r'/}
text=${text//$'\t'/ }
[ -n "$text" ] || exit 0
if [ "${text: -1}" != $'\n' ]; then text+=$'\n'; fi
text=${text//\\/\\\\}
text=${text//\"/\\\"}
text=${text//$'\n'/\\n}
printf '{"hookSpecificOutput":{"hookEventName":"%s","additionalContext":"%s"}}\n' "$event" "$text"
selftime_bash "hook inject-level $level [bash]"
