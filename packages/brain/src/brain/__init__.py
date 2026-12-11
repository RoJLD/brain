"""brain: the owner's records (DDR, SR, AR), their zero-token capture, and token-free graph commands.

The capture path (``brain.capture``, run by the brain's hooks) uses the standard library only. The commands that
read or write YAML (``brain record``, ``brain item``) import PyYAML when they run.
"""

__version__ = "0.11.0"

import sys as _sys
import time as _time

_started = (_time.time(), _time.perf_counter())  # brain.selftime: a command is timed from the engine's import

# pip's Windows launcher (brain.exe, and the installer's copy in <BRAIN_HOME>/bin) is a zip archive that Python runs
# from sys.path[0]. Left there, the first importlib.metadata lookup opens it and keeps it open for the process's
# life, so the installer could neither replace nor rename the launcher while this brain ran: brain release apply held
# the very launcher its install swaps (wi-brain-release-apply-launcher-swap). Nothing of brain's is imported from it
# (an archive brain itself came from, a frozen bundle with its dependencies, stays).
if _sys.path and _sys.path[0][-4:].lower() == ".exe" and not __file__.startswith(_sys.path[0]):
    del _sys.path[0]
