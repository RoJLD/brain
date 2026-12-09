#!/usr/bin/env bash
# SessionStart and SubagentStart: the session's workspace (brain.workspace, wi-brain-workspace-session-start): one
# banner line (its project, typologies, stage, packs) and only the active packs' rule deltas, each within its line
# budget (brain lint rules counts them); the core's rules stay inject-rules.sh's. Read from the cached workspace
# (<BRAIN_HOME>/cache/workspace/<project>.json, resolved again when its inputs changed); nothing outside a registered
# project, nothing from an engine without brain.workspace; never fails (errors go to <BRAIN_HOME>/ledger/errors.log).
# Uses the brain command's venv (PyYAML), else $BRAIN_PYTHON, python3 or python, skipping the Windows Store stubs;
# without a Python 3 it does nothing.
{ . "${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/common.sh" || { selftime_bash() { :; }; brain_python() { return 1; }; }; } 2>/dev/null  # brain_t0, selftime_bash, brain_python
root="${CLAUDE_PLUGIN_ROOT:-${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/..}"
home="${BRAIN_HOME:-${USERPROFILE:-$HOME}/.brain}"

brain_python "$home/venv/Scripts/python.exe" "$home/venv/bin/python" "${BRAIN_PYTHON:-}" python3 python && BRAIN_HOOK_T0=$brain_t0 "$brain_py" -X utf8 -I "$root/hooks/workspace.py" "${1:-SessionStart}" 2>/dev/null
exit 0
