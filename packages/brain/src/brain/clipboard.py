"""A command copied from the cockpit (wi-brain-tui-command-blocks): the terminal's own way (OSC 52, Textual's
``copy_to_clipboard``, which goes through SSH) and, on this machine's desktop, the system's tool: Set-Clipboard, pbcopy,
wl-copy or xclip. Over SSH the tool would write the far machine's clipboard: only the terminal's way is used there.

What is copied is given to the tool on its standard input, never on a command line, and is never logged.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

WAIT_S = 20.0   # PowerShell alone took 1.7 to 5 s to start on a busy machine; the cockpit copies in a worker
# the text read as UTF-8 whatever the console's code page; an empty line at its end is not added
_POWERSHELL = ("[Console]::InputEncoding = [Text.UTF8Encoding]::new($false); "
               "Set-Clipboard -Value ([Console]::In.ReadToEnd())")


def tool(env: dict | None = None, system: str | None = None, which=shutil.which) -> list[str] | None:
    """The program that writes this desktop's clipboard from its standard input; None over SSH or without one."""
    env = os.environ if env is None else env
    system = sys.platform if system is None else system
    if env.get("SSH_CONNECTION") or env.get("SSH_TTY"):
        return None
    if system == "win32":
        return ["powershell", "-NoProfile", "-Command", _POWERSHELL]
    if system == "darwin":
        return ["pbcopy"]
    if env.get("WAYLAND_DISPLAY") and which("wl-copy"):
        return ["wl-copy"]
    if env.get("DISPLAY") and which("xclip"):
        return ["xclip", "-selection", "clipboard"]
    return None


def copy(text: str, env: dict | None = None, run=subprocess.run) -> str:
    """Copy with the desktop's tool: its name, or '' when there is none or it failed (the terminal's way is then all
    there is)."""
    cmd = tool(env)
    if cmd is None:
        return ""
    try:
        done = run(cmd, input=text, text=True, encoding="utf-8", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=WAIT_S)
    except (OSError, subprocess.SubprocessError):
        return ""
    return cmd[0] if done.returncode == 0 else ""
