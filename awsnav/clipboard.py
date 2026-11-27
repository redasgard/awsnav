"""Copy text to the operating system clipboard.

Terminals only sometimes honour the OSC 52 escape sequence that Textual sends,
so awsnav also hands the text to the platform's clipboard tool. Under WSL that
is Windows' ``clip.exe``, so copied values can be pasted into Windows apps.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from functools import lru_cache

_WSL_CLIP = "/mnt/c/Windows/System32/clip.exe"


@lru_cache(maxsize=1)
def is_wsl() -> bool:
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        with open("/proc/sys/kernel/osrelease", encoding="utf-8") as fh:
            return "microsoft" in fh.read().lower()
    except OSError:
        return False


def copy_command() -> tuple[list[str], str] | None:
    """The command that writes stdin to the clipboard, and the encoding it expects."""
    if is_wsl():
        clip = shutil.which("clip.exe") or (_WSL_CLIP if os.path.exists(_WSL_CLIP) else None)
        if clip:
            # clip.exe reads UTF-16LE correctly (a BOM would be pasted too); UTF-8 garbles non-ASCII text.
            return [clip], "utf-16-le"
    if platform.system() == "Darwin" and shutil.which("pbcopy"):
        return ["pbcopy"], "utf-8"
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
        return ["wl-copy"], "utf-8"
    if os.environ.get("DISPLAY"):
        if shutil.which("xclip"):
            return ["xclip", "-selection", "clipboard"], "utf-8"
        if shutil.which("xsel"):
            return ["xsel", "--clipboard", "--input"], "utf-8"
    return None


def copy_to_system(text: str) -> str | None:
    """Copy ``text``; return None on success, or why it could not be copied."""
    command = copy_command()
    if command is None:
        return "no clipboard tool found (install wl-clipboard or xclip)"
    argv, encoding = command
    try:
        subprocess.run(
            argv,
            input=text.encode(encoding),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"{os.path.basename(argv[0])} failed: {exc}"
    return None
