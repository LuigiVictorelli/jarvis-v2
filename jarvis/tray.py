import ctypes as ct
import logging
import time
from contextlib import ExitStack, contextmanager
from ctypes import wintypes as w
from pathlib import Path
from queue import SimpleQueue
from threading import Thread

import win32api
import win32con as c
import win32gui as gui

from probes.grok.overlay import overlay

from . import voice

logger = logging.getLogger(__name__)

MONITOR = "primary"
TRAY = c.WM_APP + 1
TEXT = c.WM_APP + 2
user = ct.WinDLL("user32", use_last_error=True)
user.SetWinEventHook.restype = w.HANDLE
EVENT_PROC = ct.WINFUNCTYPE(
    None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD
)


class Events:
    def __init__(self):
        self.foreground = self.focus = 0
        self.active = None

    def record(self, hook, event, hwnd, obj, child, tid, tick):
        if event == c.EVENT_SYSTEM_FOREGROUND:
            self.foreground += 1
            name = "EVENT_SYSTEM_FOREGROUND"
        else:
            self.focus += 1
            name = "EVENT_OBJECT_FOCUS"
        pid = w.DWORD()
        user.GetWindowThreadProcessId(w.HWND(hwnd), ct.byref(pid))
        logger.info(
            "%s tick=%d hwnd=%s pid=%d object=%d child=%d thread=%d exchange=%s",
            name,
            tick,
            hwnd,
            pid.value,
            obj,
            child,
            tid,
            self.active,
        )

    @contextmanager
    def exchange(self, bot):
        start = self.foreground, self.focus
        self.active = bot
        logger.info("exchange start bot=%s", bot)
        try:
            yield
        finally:
            self.active = None
            logger.info(
                "exchange end bot=%s foreground=%d focus=%d",
                bot,
                self.foreground - start[0],
                self.focus - start[1],
            )

    @contextmanager
    def observe(self):
        callback = EVENT_PROC(self.record)
        with ExitStack() as hooks:
            for event in (c.EVENT_SYSTEM_FOREGROUND, c.EVENT_OBJECT_FOCUS):
                hook = user.SetWinEventHook(event, event, None, callback, 0, 0, 0)
                if not hook:
                    raise ct.WinError(ct.get_last_error())
                hooks.callback(user.UnhookWinEvent, w.HANDLE(hook))
            try:
                yield
            finally:
                logger.info(
                    "totals foreground=%d focus=%d", self.foreground, self.focus
                )


def display():
    for handle, _, _ in win32api.EnumDisplayMonitors():
        info = win32api.GetMonitorInfo(int(handle))
        if info["Device"] == MONITOR or (MONITOR == "primary" and info["Flags"] & 1):
            x, y = w.UINT(), w.UINT()
            ct.OleDLL("shcore").GetDpiForMonitor(
                w.HMONITOR(int(handle)), 0, ct.byref(x), ct.byref(y)
            )
            return info["Work"], x.value
    raise RuntimeError(f"Missing monitor {MONITOR}")


class Card:
    def __init__(self):
        self.lifetime = ExitStack()
        self.deadline = 0.0

    def show(self, bot, body):
        self.close()
        work, dpi = display()
        self.lifetime.enter_context(
            overlay(body, work, dpi, bot=bot, bottom_right=True)
        )
        self.deadline = time.monotonic() + 10
        logger.info("card shown bot=%s", bot)

    def expire(self):
        if self.deadline and time.monotonic() >= self.deadline:
            self.close()

    def close(self):
        self.lifetime.close()
        self.deadline = 0.0


def register(cls, window_proc):
    cls.hInstance = win32api.GetModuleHandle(None)
    cls.lpszClassName = "JarvisTray"
    cls.lpfnWndProc = window_proc
    gui.RegisterClass(cls)
    return cls.lpszClassName, cls.hInstance


def notify(action, data):
    gui.Shell_NotifyIcon(action, data)


def run(grok_only):
    if not user.SetProcessDpiAwarenessContext(ct.c_void_p(-4)):
        raise ct.WinError(ct.get_last_error())

    events = Events()
    card = Card()
    pending = SimpleQueue()
    restart = gui.RegisterWindowMessage("TaskbarCreated")

    def publish(bot, body):
        pending.put((bot, body))
        gui.PostMessage(hwnd, TEXT, 0, 0)

    def window_proc(window, message, wp, lp):
        if message == TRAY and lp == c.WM_RBUTTONUP:
            menu = gui.CreatePopupMenu()
            try:
                user.AppendMenuW(w.HMENU(menu), c.MF_STRING, 1, "Quit")
                x, y = gui.GetCursorPos()
                command = user.TrackPopupMenu(
                    w.HMENU(menu),
                    c.TPM_RETURNCMD | c.TPM_RIGHTBUTTON,
                    x,
                    y,
                    0,
                    w.HWND(window),
                    None,
                )
                if command == 1:
                    gui.PostQuitMessage(0)
            finally:
                user.DestroyMenu(w.HMENU(menu))
        elif message == TEXT:
            if not pending.empty():
                try:
                    card.show(*pending.get_nowait())
                except Exception:
                    logger.exception("Could not display reply")
        elif message == c.WM_TIMER:
            card.expire()
        elif message == restart:
            notify(gui.NIM_ADD, icon)
        elif message == c.WM_CLOSE:
            gui.PostQuitMessage(0)
        else:
            return gui.DefWindowProc(window, message, wp, lp)
        return 0

    name, instance = register(gui.WNDCLASS(), window_proc)
    with events.observe(), ExitStack() as resources:
        hwnd = gui.CreateWindowEx(
            c.WS_EX_TOOLWINDOW | c.WS_EX_NOACTIVATE,
            name,
            "Jarvis",
            c.WS_POPUP,
            0,
            0,
            0,
            0,
            0,
            0,
            instance,
            None,
        )
        logger.info("tray hwnd=%s grok_only=%s", hwnd, grok_only)
        resources.callback(gui.DestroyWindow, hwnd)
        image = gui.LoadImage(
            0,
            str(Path(__file__).with_name("jarvis.ico")),
            c.IMAGE_ICON,
            0,
            0,
            c.LR_LOADFROMFILE | c.LR_DEFAULTSIZE,
        )
        resources.callback(gui.DestroyIcon, image)
        flags = gui.NIF_ICON | gui.NIF_MESSAGE | gui.NIF_TIP
        icon = (
            hwnd,
            1,
            flags,
            TRAY,
            image,
            "Jarvis (Grok Bot only)" if grok_only else "Jarvis",
        )
        notify(gui.NIM_ADD, icon)
        resources.callback(notify, gui.NIM_DELETE, (hwnd, 1))
        resources.callback(card.close)
        if not user.SetTimer(w.HWND(hwnd), 1, 50, None):
            raise ct.WinError(ct.get_last_error())
        resources.callback(user.KillTimer, w.HWND(hwnd), 1)
        Thread(target=voice.run, args=(grok_only, events, publish), daemon=True).start()
        gui.PumpMessages()
