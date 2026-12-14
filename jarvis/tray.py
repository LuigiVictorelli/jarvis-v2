import ctypes as ct
import logging
import os
import time
from contextlib import ExitStack, contextmanager
from ctypes import wintypes as w
from pathlib import Path
from queue import SimpleQueue
from threading import Thread

import win32api
import win32con as c
import win32gui as gui

from probes.grok.overlay import ReplyTooLong, overlay

from . import voice

logger = logging.getLogger(__name__)

MONITOR = os.environ.get("JARVIS_MONITOR", "primary")
TRAY = c.WM_APP + 1
UPDATE = c.WM_APP + 2
user = ct.WinDLL("user32", use_last_error=True)
user.SetWinEventHook.restype = w.HANDLE
EVENT_PROC = ct.WINFUNCTYPE(
    None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD
)


class Events:
    def __init__(self):
        self.foreground = self.focus = 0
        self.menu = False
        self.menu_foreground = self.menu_focus = 0
        self.active = None

    def record(self, hook, event, hwnd, obj, child, tid, tick):
        if event == c.EVENT_SYSTEM_FOREGROUND:
            self.foreground += 1
            self.menu_foreground += self.menu
            name = "EVENT_SYSTEM_FOREGROUND"
        else:
            self.focus += 1
            self.menu_focus += self.menu
            name = "EVENT_OBJECT_FOCUS"
        pid = w.DWORD()
        user.GetWindowThreadProcessId(w.HWND(hwnd), ct.byref(pid))
        logger.info(
            "%s tick=%d hwnd=%s pid=%d object=%d child=%d thread=%d exchange=%s menu=%s",
            name,
            tick,
            hwnd,
            pid.value,
            obj,
            child,
            tid,
            self.active,
            self.menu,
        )

    @property
    def counts(self):
        return self.foreground - self.menu_foreground, self.focus - self.menu_focus

    def report(self, label, start):
        fg, focus = self.counts
        logger.info("%s foreground=%d focus=%d", label, fg - start[0], focus - start[1])

    @contextmanager
    def exchange(self, bot):
        start = self.counts
        self.active = bot
        logger.info("exchange start bot=%s", bot)
        try:
            yield
        finally:
            self.active = None
            self.report(f"exchange end bot={bot}", start)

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
                logger.info("outside menu foreground=%d focus=%d", *self.counts)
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


class Card:
    def __init__(self):
        self.lifetime = ExitStack()
        self.deadline = 0.0

    def show(self, bot, body, events=None):
        self.close()
        work, dpi = display()
        with ExitStack() as resources:
            if events is not None:
                resources.callback(events.report, "card closed", events.counts)
            while True:
                try:
                    resources.enter_context(
                        overlay(body, work, dpi, bot=bot, bottom_right=True)
                    )
                    break
                except ReplyTooLong:
                    if len(body) <= 2:
                        raise
                    body = body[: len(body) // 2].rstrip() + "…"
            self.lifetime = resources.pop_all()
        self.deadline = time.monotonic() + 10
        logger.info("card shown bot=%s", bot)

    def expire(self):
        if self.deadline and time.monotonic() >= self.deadline:
            self.close()

    def close(self):
        self.lifetime.close()
        self.deadline = 0.0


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
    card = Card()
    pending: SimpleQueue[voice.Reply | str] = SimpleQueue()
    restart = gui.RegisterWindowMessage("TaskbarCreated")

    def publish(update):
        pending.put(update)
        gui.PostMessage(hwnd, UPDATE, 0, 0)

    def window_proc(window, message, wp, lp):
        nonlocal icon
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
        elif message == UPDATE:
            if not pending.empty():
                update = pending.get_nowait()
                try:
                    if isinstance(update, voice.Reply):
                        card.show(update.bot, update.body, events)
                    else:
                        icon = (*icon[:5], f"{title} - {update}")
                        notify(gui.NIM_MODIFY, icon)
                except Exception:
                    logger.exception("Could not update Jarvis")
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
        icon = (hwnd, 1, flags, TRAY, image, f"{title} - starting")
        notify(gui.NIM_ADD, icon)
        resources.callback(notify, gui.NIM_DELETE, (hwnd, 1))
        resources.callback(card.close)
        if not user.SetTimer(w.HWND(hwnd), 1, 50, None):
            raise ct.WinError(ct.get_last_error())
        resources.callback(user.KillTimer, w.HWND(hwnd), 1)
        Thread(target=voice.run, args=(grok_only, events, publish), daemon=True).start()
        gui.PumpMessages()
