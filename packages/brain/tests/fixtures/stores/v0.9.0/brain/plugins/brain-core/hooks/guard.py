"""Hook entry point, run by guard.sh as ``python -X utf8 -I guard.py`` (the PreToolUse guards of brain.guards).

``-X utf8``: its stdout is UTF-8 whatever the console's codepage (its stdin is read as bytes).
``-I`` keeps the user's site-packages and PYTHONPATH out; the plugin root goes first on the
path, for a plugin folder that still holds the brain package; else the interpreter's own brain (the installed engine).
When the call's soft deadline passed (brain.guards.OUT_OF_TIME), the judging thread may still run: the process leaves
at once, its decision and exec event written, without waiting for it.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from brain import guards  # noqa: E402

try:
    from brain.selftime import hook  # its exec event, and an error event for what it catches
except ImportError:  # an engine older than its hooks: untimed
    sys.exit(guards.main())
rc = hook(" ".join(["hook guard", *sys.argv[1:2]]), guards.main)
if getattr(guards, "OUT_OF_TIME", False):
    sys.stdout.flush()
    os._exit(rc or 0)
sys.exit(rc)
