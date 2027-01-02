"""A real terminal opened from the cockpit (wi-brain-tui-command-blocks, UX-14): in a command's folder with nothing typed,
or running ``brain queue apply ID --tty``, which shows the command, asks, runs it with the terminal as its own (a
question, a password) and logs it. The command itself is never on the terminal's command line.

``settings.terminal`` in tui.json says which:

  auto        Windows Terminal, else a PowerShell window; Terminal on macOS; the desktop's terminal on Linux; the
              cockpit suspended over SSH or without a display;
  wt          Windows Terminal;
  powershell  a PowerShell window;
  suspend     the cockpit's own terminal: the cockpit leaves the screen while it runs, and comes back;
  a template  a command of the owner's with ``{cwd}``, and ``{command}`` where a command to run goes as its own words:
              ``kitty --directory {cwd} {command}``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

NAMED = ("auto", "wt", "powershell", "suspend")
SUSPEND = "suspend"
# a Linux desktop's terminals: the words before the command, {cwd} the folder
LINUX = (("gnome-terminal", ["gnome-terminal", "--working-directory={cwd}"], ["--"]),
         ("konsole", ["konsole", "--workdir", "{cwd}"], ["-e"]),
         ("xfce4-terminal", ["xfce4-terminal", "--working-directory={cwd}"], ["-x"]),
         ("kitty", ["kitty", "--directory", "{cwd}"], []),
         ("alacritty", ["alacritty", "--working-directory", "{cwd}"], ["-e"]),
         ("x-terminal-emulator", ["x-terminal-emulator"], ["-e"]),
         ("xterm", ["xterm"], ["-e"]))


def check(text: str) -> str:
    """A value of ``settings.terminal``; ValueError says why it is refused."""
    from . import detail
    text = " ".join(str(text or "").split())
    if text in NAMED:
        return text
    words = detail.split(text)
    if "{cwd}" not in text or len(words) < 2 or "{" in words[0]:
        raise ValueError(f"{text!r}: one of {', '.join(NAMED)}, or a command with {{cwd}} (and {{command}} where a command "
                         "to run goes)")
    if "{command}" in text and "{command}" not in words:
        raise ValueError(f"{text!r}: {{command}} stands as a word of its own")
    return text


def _wt(cwd: str, command: list[str]) -> list[str]:
    """A new tab of Windows Terminal, which cuts its command line at each ``;``: one inside a word is escaped."""
    return ["wt", "-w", "0", "new-tab", "-d", *(w.replace(";", "\\;") for w in (cwd, *command))]


def _powershell(command: list[str]) -> list[str]:
    if not command:
        return ["powershell", "-NoLogo"]
    words = " ".join("'" + w.replace("'", "''") + "'" for w in command)
    return ["powershell", "-NoLogo", "-NoProfile", "-Command", "& " + words]


def plan(cwd, command: list[str] | None = None, setting: str = "auto", *, env: dict | None = None,
         system: str | None = None, which=shutil.which) -> tuple[str, list[str]]:
    """(how, the words that open it): ``wt``, ``powershell``, ``window`` or ``suspend`` (the words then run in the
    cockpit's own terminal)."""
    env, system = os.environ if env is None else env, system or sys.platform
    command, cwd = list(command or []), str(cwd)
    if setting not in NAMED:
        from . import detail
        words = []
        for w in detail.split(check(setting)):
            words += command if w == "{command}" else [w.replace("{cwd}", cwd)]
        if command and "{command}" not in setting:
            raise ValueError("settings.terminal has no {command}: it opens a folder only")
        return "window", words
    far = bool(env.get("SSH_CONNECTION") or env.get("SSH_TTY"))
    if setting == "wt" or (setting == "auto" and system == "win32" and not far and which("wt")):
        return "wt", _wt(cwd, command)
    if setting == "powershell" or (setting == "auto" and system == "win32" and not far):
        return "powershell", _powershell(command)
    if setting == "auto" and not far:
        if system == "darwin" and not command:   # open -a takes a folder, not a command
            return "window", ["open", "-a", "Terminal", cwd]
        if system != "darwin" and (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
            for name, words, before in LINUX:
                if which(name):
                    return "window", [w.replace("{cwd}", cwd) for w in words] + (before + command if command else [])
    return SUSPEND, command or _shell(env, system)


def _shell(env: dict, system: str) -> list[str]:
    return ["powershell", "-NoLogo"] if system == "win32" else [env.get("SHELL") or "sh"]


def opened(cwd, command: list[str] | None = None, setting: str = "auto", *, popen=subprocess.Popen) -> tuple[str, list[str]]:
    """Open it, unless it is the cockpit's own terminal (the caller suspends, then calls :func:`inside`). OSError when
    the terminal cannot start, ValueError for a folder that is gone."""
    if not Path(cwd).is_dir():
        raise ValueError(f"{cwd}: no such folder on this machine")
    how, words = plan(cwd, command, setting)
    if how != SUSPEND:
        kw = {"creationflags": getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10)} if how == "powershell" else {
            "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        popen(words, cwd=str(cwd), **kw)
    return how, words


def inside(cwd, words: list[str], *, command: bool, run=subprocess.run) -> int:
    """In the cockpit's own terminal, once it has left the screen: the command, or a shell until ``exit``."""
    print(f"\n{'brain tui waits; it comes back when this ends' if command else 'brain tui waits: exit comes back to it'}"
          f"\nin {cwd}\n", flush=True)
    return run(words, cwd=str(cwd)).returncode
