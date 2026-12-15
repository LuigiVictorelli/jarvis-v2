import ctypes as ct
import logging
import os
from contextlib import ExitStack, contextmanager
from ctypes import wintypes as w
from pathlib import Path
from queue import SimpleQueue
from threading import Thread
from typing import NamedTuple

import win32api
import win32con as c
import win32gui as gui

from . import voice
from .overlay import Frost

logger = logging.getLogger(__name__)

MONITOR = os.environ.get("JARVIS_MONITOR", "primary")
TRAY = c.WM_APP + 1
UPDATE = c.WM_APP + 2
WM_DPICHANGED = 0x02E0
user = ct.WinDLL("user32", use_last_error=True)
user.GetForegroundWindow.restype = w.HWND
user.SetWinEventHook.restype = w.HANDLE
EVENT_PROC = ct.WINFUNCTYPE(
    None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD
)


class Exchange(NamedTuple):
    bot: str
    foreground_count: int
    entry_hwnd: int | None
    window: tuple[int, int, int] | None = None

    def allows_focus(self, hwnd, pid, foreground_count):
        if self.window is None or self.foreground_count != foreground_count:
            return False
        target, renderer, process = self.window
        return (
            pid != 0
            and pid == process
            and hwnd in (target, renderer)
            and self.entry_hwnd == target == user.GetForegroundWindow()
        )


class Counts(NamedTuple):
    foreground: int
    raw_focus: int
    grok_focus: int
    total_foreground: int


class Events:
    def __init__(self):
        self.foreground = self.focus = 0
        self.menu = False
        self.menu_foreground = self.menu_focus = 0
        self.counts = Counts(0, 0, 0, 0)
        self.active: Exchange | None = None

    def connected(self, window):
        if self.active is not None:
            self.active = self.active._replace(window=window)

    def record(self, hook, event, hwnd, obj, child, tid, tick):
        active = self.active
        pid = w.DWORD()
        user.GetWindowThreadProcessId(w.HWND(hwnd), ct.byref(pid))
        grok = self.counts.grok_focus
        if event == c.EVENT_SYSTEM_FOREGROUND:
            self.foreground += 1
            self.menu_foreground += self.menu
            name = "EVENT_SYSTEM_FOREGROUND"
            classification = "foreground"
        else:
            self.focus += 1
            self.menu_focus += self.menu
            name = "EVENT_OBJECT_FOCUS"
            if self.menu:
                classification = "menu_focus"
            elif (
                active
                and active.allows_focus(hwnd, pid.value, self.foreground)
                and active is self.active
            ):
                grok += 1
                classification = "allowed_grok_focus"
            else:
                classification = "unexpected_focus"
        self.counts = Counts(
            self.foreground - self.menu_foreground,
            self.focus - self.menu_focus,
            grok,
            self.foreground,
        )
        logger.info(
            "%s tick=%d hwnd=%s pid=%d object=%d child=%d thread=%d "
            "exchange=%s menu=%s classification=%s",
            name,
            tick,
            hwnd,
            pid.value,
            obj,
            child,
            tid,
            active.bot if active else None,
            self.menu,
            classification,
        )

    def report(self, label: str, start: Counts, *other_labels: str):
        end = self.counts
        raw = end.raw_focus - start.raw_focus
        grok = end.grok_focus - start.grok_focus
        for name in (label, *other_labels):
            logger.info(
                "%s foreground=%d focus=%d grok_focus=%d raw_focus=%d",
                name,
                end.foreground - start.foreground,
                raw - grok,
                grok,
                raw,
            )

    @contextmanager
    def exchange(self, bot):
        start = self.counts
        self.active = Exchange(bot, start.total_foreground, user.GetForegroundWindow())
        logger.info("exchange start bot=%s", bot)
        try:
            yield
        finally:
            self.active = None
            self.report(f"exchange end bot={bot}", start, "voice turn ended")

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
                    "outside menu foreground=%d focus=%d",
                    self.counts.foreground,
                    self.counts.raw_focus,
                )
                logger.info(
                    "totals foreground=%d focus=%d", self.foreground, self.focus
                )


def display():
    primary = None
    for handle, _, _ in win32api.EnumDisplayMonitors():
        info = win32api.GetMonitorInfo(int(handle))
        if info["Flags"] & 1:
            primary = handle, info
        if info["Device"].split("\\")[-1].casefold() == MONITOR.casefold():
            break
    else:
        if primary is None:
            raise RuntimeError("Missing primary monitor")
        if MONITOR.casefold() != "primary":
            logger.warning("Missing monitor %s, using primary", MONITOR)
        handle, info = primary
    x, y = w.UINT(), w.UINT()
    ct.OleDLL("shcore").GetDpiForMonitor(
        w.HMONITOR(int(handle)), 0, ct.byref(x), ct.byref(y)
    )
    logger.info("display=%s work=%s dpi=%d", info["Device"], info["Work"], x.value)
    return info["Work"], x.value


def menu_command(window):
    menu = gui.CreatePopupMenu()
    try:
        if not user.AppendMenuW(w.HMENU(menu), c.MF_STRING, 1, "Quit"):
            raise ct.WinError(ct.get_last_error())
        x, y = gui.GetCursorPos()
        user.SetForegroundWindow(w.HWND(window))
        return user.TrackPopupMenu(
            w.HMENU(menu),
            c.TPM_RETURNCMD | c.TPM_NONOTIFY | c.TPM_RIGHTBUTTON,
            x,
            y,
            0,
            w.HWND(window),
            None,
        )
    finally:
        user.DestroyMenu(w.HMENU(menu))
        gui.PostMessage(window, c.WM_NULL, 0, 0)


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
    frost = None
    pending: SimpleQueue[voice.Update] = SimpleQueue()
    restart = gui.RegisterWindowMessage("TaskbarCreated")

    def publish(update: voice.Update):
        pending.put(update)
        gui.PostMessage(hwnd, UPDATE, 0, 0)

    def tooltip(label):
        nonlocal icon
        icon = (*icon[:5], f"{title} - {label}")
        try:
            notify(gui.NIM_MODIFY, icon)
        except Exception:
            logger.exception("Could not update tray icon")

    def window_proc(window, message, wp, lp):
        if message == TRAY and lp == c.WM_RBUTTONUP:
            logger.info("tray menu opened")
            events.menu = True
            try:
                if menu_command(window) == 1:
                    logger.info("Quit selected")
                    gui.PostQuitMessage(0)
            except Exception:
                logger.exception("Tray menu failed")
            finally:
                events.menu = False
        elif message == UPDATE and frost is not None and not pending.empty():
            update = pending.get_nowait()
            try:
                frost.update(update)
                logger.info(
                    "status=%s reply=%s", update.label, update.reply is not None
                )
            except Exception:
                logger.exception("Could not update Frost")
                tooltip("Overlay failed, see log")
            else:
                tooltip(update.label)
        elif frost is not None and message in (
            c.WM_DISPLAYCHANGE,
            c.WM_SETTINGCHANGE,
            WM_DPICHANGED,
        ):
            try:
                frost.place(*display())
            except Exception:
                logger.exception("Could not place Frost")
                tooltip("Overlay failed, see log")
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
        logger.info("tray pid=%s hwnd=%s grok_only=%s", os.getpid(), hwnd, grok_only)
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
        title = "Jarvis (Grok Bot only)" if grok_only else "Jarvis"
        starting = voice.Update(voice.Phase.OTHER, "Starting")
        icon = (hwnd, 1, flags, TRAY, image, f"{title} - {starting.label}")
        notify(gui.NIM_ADD, icon)
        resources.callback(notify, gui.NIM_DELETE, (hwnd, 1))
        resources.callback(events.report, "overlay closed", events.counts)
        try:
            frost = Frost(*display())
            resources.callback(frost.close)
            frost.update(starting)
        except Exception:
            logger.exception("Could not start Frost")
            tooltip("Overlay failed, see log")
        else:
            logger.info("status=%s hwnd=%s", starting.label, frost.hwnd)
            Thread(
                target=voice.run, args=(grok_only, events, publish), daemon=True
            ).start()
        gui.PumpMessages()
