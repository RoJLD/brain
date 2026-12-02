"""Hook entry point, run by workspace.sh as ``python -X utf8 -I workspace.py <event>``.

``-X utf8``: its stdout is UTF-8 whatever the console's codepage (its stdin is read as bytes).
``-I`` keeps the user's site-packages and PYTHONPATH out; the plugin root goes first on the
path, for a plugin folder that still holds the brain package; else the interpreter's own brain (the installed engine).
An engine older than this hook (no brain.workspace) injects nothing: the session starts as before.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from brain.workspace import hook_main
except ImportError as exc:
    # an engine without brain.workspace or its hook_main is only behind; another missing module is a broken engine
    if isinstance(exc, ModuleNotFoundError) and exc.name not in ("brain", "brain.workspace"):
        try:
            from brain.capture import _log_error
            _log_error("workspace-start", exc)
        except Exception:  # noqa: BLE001 - a hook never breaks a session start
            pass
    sys.exit(0)   # an engine behind its hooks (sync-engine-ahead-of-pin): nothing rather than a wrong workspace

try:
    from brain.selftime import hook  # its exec event, and an error event for what it catches
except ImportError:  # an engine older than its hooks: untimed
    sys.exit(hook_main(sys.argv[1:]))
sys.exit(hook("hook workspace", hook_main, sys.argv[1:]))
