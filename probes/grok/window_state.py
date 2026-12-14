import ctypes as ct
from ctypes import wintypes as w

from send import GA_ROOT, bounds, user


class WindowPlacement(ct.Structure):
    _fields_ = [
        ("length", w.UINT),
        ("flags", w.UINT),
        ("show", w.UINT),
        ("min_position", w.POINT),
        ("max_position", w.POINT),
        ("normal", w.RECT),
    ]


class MonitorInfo(ct.Structure):
    _fields_ = [
        ("size", w.DWORD),
        ("monitor", w.RECT),
        ("work", w.RECT),
        ("flags", w.DWORD),
        ("device", w.WCHAR * 32),
    ]


class GuiThreadInfo(ct.Structure):
    _fields_ = [
        ("size", w.DWORD),
        ("flags", w.DWORD),
        ("active", w.HWND),
        ("focus", w.HWND),
        ("capture", w.HWND),
        ("menu", w.HWND),
        ("move_size", w.HWND),
        ("caret", w.HWND),
        ("caret_rect", w.RECT),
    ]


def rect(r):
    return r.left, r.top, r.right, r.bottom


def frame(hwnd):
    area = w.RECT()
    dwm_extended_frame_bounds = 9
    ct.oledll.dwmapi.DwmGetWindowAttribute(
        w.HWND(hwnd), dwm_extended_frame_bounds, ct.byref(area), ct.sizeof(area)
    )
    return rect(area)


def keyboard():
    gui = GuiThreadInfo(ct.sizeof(GuiThreadInfo))
    if not user.GetGUIThreadInfo(0, ct.byref(gui)):
        raise ct.WinError(ct.get_last_error())
    return gui.active, gui.focus


def snapshot(hwnd):
    user.MonitorFromWindow.restype = w.HMONITOR
    monitor = w.HMONITOR(user.MonitorFromWindow(hwnd, 2))
    placement = WindowPlacement(ct.sizeof(WindowPlacement))
    if not user.GetWindowPlacement(hwnd, ct.byref(placement)):
        raise ct.WinError(ct.get_last_error())
    info = MonitorInfo(ct.sizeof(MonitorInfo))
    if not user.GetMonitorInfoW(monitor, ct.byref(info)):
        raise ct.WinError(ct.get_last_error())
    active, focus = keyboard()
    foreground = user.GetForegroundWindow()
    minimized = bool(user.IsIconic(hwnd))
    area = None if minimized else frame(hwnd)
    hits = []
    if area:
        left, top, right, bottom = area
        for x in (left + 12, (left + right) // 2, right - 13):
            for y in (top + 12, (top + bottom) // 2, bottom - 13):
                hit = user.WindowFromPoint(w.POINT(x, y))
                hits.append(user.GetAncestor(hit, GA_ROOT))
    above = []
    window = user.GetWindow(hwnd, 3)
    while window:
        if user.IsWindowVisible(window):
            above.append(window)
        window = user.GetWindow(window, 3)
    return {
        "target": hwnd,
        "bounds": bounds(hwnd),
        "frame": area,
        "normal": rect(placement.normal),
        "show": placement.show,
        "flags": placement.flags,
        "minimized": minimized,
        "maximized": bool(user.IsZoomed(hwnd)),
        "previous": user.GetWindow(hwnd, 3),
        "next": user.GetWindow(hwnd, 2),
        "visible_above": above,
        "monitor": info.device,
        "screen": rect(info.monitor),
        "work": rect(info.work),
        "primary": bool(info.flags & 1),
        "dpi": user.GetDpiForWindow(hwnd),
        "foreground": foreground,
        "foreground_frame": frame(foreground),
        "active": active,
        "focus": focus,
        "focus_root": user.GetAncestor(focus, GA_ROOT),
        "hits": hits,
    }
