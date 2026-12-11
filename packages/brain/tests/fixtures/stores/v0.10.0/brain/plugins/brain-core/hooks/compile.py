"""Hook entry point, run by compile.sh as ``python -X utf8 -I compile.py session-end`` (standard library only).
``-I`` keeps the user's site-packages and PYTHONPATH out; the plugin root goes first on the path, for a plugin folder
that still holds the brain package; else the interpreter's own brain (the installed engine). The job itself runs
detached (``brain.compiled.job_argv``), never in the hook.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from brain.compiled import hook_main  # noqa: E402
except ImportError:  # an engine older than its hooks: nothing to compile
    sys.exit(0)
try:
    from brain.selftime import hook  # its exec event, and an error event for what it catches
except ImportError:  # pragma: no cover - an engine older than its hooks: untimed
    sys.exit(hook_main(sys.argv[1:]))
sys.exit(hook(" ".join(["hook compile", *sys.argv[1:2]]), hook_main, sys.argv[1:]))
