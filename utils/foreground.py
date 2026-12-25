"""Windows: put a window in front of everything, for a video opened from Explorer. Windows stops a background program
taking focus by itself, so: the launching copy passes its right on (allow), and the window is lifted (force)."""
import logging
import sys

log = logging.getLogger(__name__)


def allow() -> None:
    """Called by the second copy (the one Explorer just started) before it hands the file over."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)            # ASFW_ANY
    except (OSError, AttributeError):
        log.debug("AllowSetForegroundWindow failed", exc_info=True)


def force(hwnd: int, keep_on_top: bool = False) -> None:
    """Lift hwnd above every window and give it the keyboard. keep_on_top: it already is always-on-top (PiP)."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        flags = 0x0001 | 0x0002 | 0x0040                              # NOSIZE | NOMOVE | SHOWWINDOW
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags)              # TOPMOST ...
        if not keep_on_top:
            user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags)          # ... and back: on top, but not stuck there
        if user32.SetForegroundWindow(hwnd):
            return
        # still refused: borrow the focused window's input queue for a moment
        other = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
        mine = kernel32.GetCurrentThreadId()
        if other and other != mine and user32.AttachThreadInput(other, mine, True):
            try:
                user32.SetForegroundWindow(hwnd)
            finally:
                user32.AttachThreadInput(other, mine, False)
    except (OSError, AttributeError):
        log.warning("could not bring the player forward", exc_info=True)
