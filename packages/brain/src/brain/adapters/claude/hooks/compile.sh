#!/usr/bin/env bash
# The compiled content's job (brain.compiled, wi-brain-compiled-content), started at SessionEnd: Python decides in a
# few milliseconds and returns; it starts the job detached (fetch main, the snapshot of main's rules in
# <BRAIN_HOME>/content/current, each level within its cap and the session's total in <BRAIN_HOME>/compiled, the
# heartbeat), unless one started less than a minute ago. Registered only when config.json compiled.on is true
# (brain.render.OPTIONAL_HOOKS); with it off the job is not started and inject-rules.sh reads the rules as before (it
# checks compiled.on itself; brain rules compile --clear removes what is left). Prints nothing,
# never fails (errors go to <BRAIN_HOME>/ledger/errors.log). Uses the brain command's venv, else $BRAIN_PYTHON,
# python3 or python, skipping the Windows Store stubs.
{ . "${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/common.sh" || { brain_python() { return 1; }; }; } 2>/dev/null  # brain_t0, brain_python
home="${BRAIN_HOME:-${USERPROFILE:-$HOME}/.brain}"
root="${CLAUDE_PLUGIN_ROOT:-${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/..}"
brain_python "$home/venv/Scripts/python.exe" "$home/venv/bin/python" "${BRAIN_PYTHON:-}" python3 python \
  && BRAIN_HOOK_T0=$brain_t0 "$brain_py" -X utf8 -I "$root/hooks/compile.py" session-end >/dev/null 2>&1
exit 0
