"""Find the window the learner is currently using (title, process, position).

Works on Windows (ctypes + psutil), macOS (osascript) and Linux/X11 (xdotool).
"""
from __future__ import annotations

import platform
import subprocess
from dataclasses import dataclass

import psutil

SYSTEM = platform.system()


@dataclass
class ActiveWindow:
    title: str
    process_name: str
    # Screen rectangle (left, top, width, height) or None for "whole monitor".
    rect: tuple[int, int, int, int] | None


def get_active_window() -> ActiveWindow | None:
    try:
        if SYSTEM == "Windows":
            return _windows()
        if SYSTEM == "Darwin":
            return _macos()
        return _linux()
    except Exception:
        return None


# --------------------------------------------------------------------------- Windows
_win_ready = False


def _windows() -> ActiveWindow | None:
    import ctypes
    from ctypes import wintypes

    global _win_ready
    user32 = ctypes.windll.user32
    if not _win_ready:
        # Make coordinates match real pixels on high-DPI screens.
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass
        _win_ready = True

    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)

    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        proc = psutil.Process(pid.value).name()
    except psutil.Error:
        proc = ""

    r = wintypes.RECT()
    rect = None
    if user32.GetWindowRect(hwnd, ctypes.byref(r)):
        w, h = r.right - r.left, r.bottom - r.top
        if w > 50 and h > 50:
            rect = (r.left, r.top, w, h)
    return ActiveWindow(buf.value, proc, rect)


# --------------------------------------------------------------------------- macOS
_MAC_SCRIPT = '''
tell application "System Events"
    set p to first application process whose frontmost is true
    set n to name of p
    set t to ""
    try
        set t to name of front window of p
    end try
    set b to ""
    try
        set {x, y} to position of front window of p
        set {w, h} to size of front window of p
        set b to (x as string) & "," & (y as string) & "," & (w as string) & "," & (h as string)
    end try
end tell
return n & "|||" & t & "|||" & b
'''


def _macos() -> ActiveWindow | None:
    out = subprocess.run(
        ["osascript", "-e", _MAC_SCRIPT], capture_output=True, text=True, timeout=3
    ).stdout.strip()
    if not out:
        return None
    parts = out.split("|||")
    name = parts[0] if parts else ""
    title = parts[1] if len(parts) > 1 else ""
    rect = None
    if len(parts) > 2 and parts[2]:
        try:
            x, y, w, h = (int(float(v)) for v in parts[2].split(","))
            rect = (x, y, w, h)
        except ValueError:
            pass
    # macOS reports VS Code as "Code" and Excel as "Microsoft Excel".
    name_map = {"microsoft excel": "excel", "code": "code"}
    return ActiveWindow(title, name_map.get(name.lower(), name), rect)


# --------------------------------------------------------------------------- Linux
def _linux() -> ActiveWindow | None:
    def run(*args: str) -> str:
        return subprocess.run(
            ["xdotool", *args], capture_output=True, text=True, timeout=2
        ).stdout.strip()

    wid = run("getactivewindow")
    if not wid:
        return None
    title = run("getwindowname", wid)
    proc = ""
    pid = run("getwindowpid", wid)
    if pid.isdigit():
        try:
            proc = psutil.Process(int(pid)).name()
        except psutil.Error:
            pass
    rect = None
    geo = run("getwindowgeometry", "--shell", wid)
    vals = dict(line.split("=", 1) for line in geo.splitlines() if "=" in line)
    try:
        rect = (int(vals["X"]), int(vals["Y"]), int(vals["WIDTH"]), int(vals["HEIGHT"]))
    except (KeyError, ValueError):
        pass
    return ActiveWindow(title, proc, rect)
