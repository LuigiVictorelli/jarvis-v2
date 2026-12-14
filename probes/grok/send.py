import argparse
import ctypes as ct
import time
import uuid
from _ctypes import COMError
from ctypes import wintypes as w
from datetime import datetime
from pathlib import Path
from typing import Any

import comtypes.client

uia: Any = comtypes.client.GetModule("UIAutomationCore.dll")
client: Any = comtypes.client.CreateObject(
    uia.CUIAutomation, interface=uia.IUIAutomation
)
user = ct.WinDLL("user32", use_last_error=True)
kernel = ct.WinDLL("kernel32", use_last_error=True)
kernel.OpenProcess.restype = w.HANDLE
user.GetForegroundWindow.restype = w.HWND
user.SetWinEventHook.restype = w.HANDLE
EVENT_SYSTEM_FOREGROUND = 3
UIA_E_ELEMENTNOTAVAILABLE = -2147220991
WinEventProc = ct.WINFUNCTYPE(
    None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD
)
BOT = "Grok Bot"
MAIN = "Grok Bot, Main Bot"


def log(message):
    print(datetime.now().astimezone().isoformat(), message, flush=True)


def process(hwnd):
    pid = w.DWORD()
    user.GetWindowThreadProcessId(w.HWND(hwnd), ct.byref(pid))
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return "unknown"
    try:
        buf = ct.create_unicode_buffer(32768)
        size = w.DWORD(len(buf))
        if not kernel.QueryFullProcessImageNameW(
            w.HANDLE(handle), 0, buf, ct.byref(size)
        ):
            return "unknown"
        return Path(buf.value).name
    finally:
        kernel.CloseHandle(w.HANDLE(handle))


class Recorder:
    def __init__(self):
        self.events = []
        self.window: tuple[int, int] | None = None
        self.callback = WinEventProc(self.record)
        self.hook = user.SetWinEventHook(
            EVENT_SYSTEM_FOREGROUND,
            EVENT_SYSTEM_FOREGROUND,
            None,
            self.callback,
            0,
            0,
            0,
        )
        if not self.hook:
            raise ct.WinError(ct.get_last_error())
        self.start = user.GetForegroundWindow()
        log(
            f"hook installed global out-of-context hwnd={self.start} exe={process(self.start)}"
        )

    def record(self, hook, event, hwnd, obj, child, tid, tick):
        self.events.append((tick, hwnd))
        log(f"EVENT_SYSTEM_FOREGROUND eventTick={tick} hwnd={hwnd} exe={process(hwnd)}")

    def pump(self):
        msg = w.MSG()
        while user.PeekMessageW(ct.byref(msg), None, 0, 0, 1):
            user.TranslateMessage(ct.byref(msg))
            user.DispatchMessageW(ct.byref(msg))

    def check(self):
        self.pump()
        if self.events or user.GetForegroundWindow() != self.start:
            raise RuntimeError("Foreground changed")
        if self.window:
            check_window(*self.window)

    def finish(self):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            self.pump()
            time.sleep(0.01)
        self.pump()
        end = user.GetForegroundWindow()
        if not user.UnhookWinEvent(w.HANDLE(self.hook)):
            raise ct.WinError(ct.get_last_error())
        log(f"hook stopped events={len(self.events)} hwnd={end} exe={process(end)}")


def elements(root, scope, prop, value):
    found = root.FindAll(scope, client.CreatePropertyCondition(prop, value))
    return [found.GetElement(i) for i in range(found.Length)]


def controls(root, kind):
    return elements(
        root, uia.TreeScope_Descendants, uia.UIA_ControlTypePropertyId, kind
    )


def legacy(element):
    if not element.CurrentIsEnabled or element.CurrentIsOffscreen:
        raise RuntimeError("Control unavailable")
    return element.GetCurrentPattern(uia.UIA_LegacyIAccessiblePatternId).QueryInterface(
        uia.IUIAutomationLegacyIAccessiblePattern
    )


def heading(root):
    heads = elements(
        root,
        uia.TreeScope_Descendants,
        uia.UIA_AutomationIdPropertyId,
        "sand-conversation-heading",
    )
    if not heads:
        return None
    (head,) = heads
    return head.CurrentName


def composer(root):
    (edit,) = [
        e
        for e in controls(root, uia.UIA_EditControlTypeId)
        if e.CurrentName == "Prompt"
    ]
    value = edit.GetCurrentPattern(uia.UIA_ValuePatternId).QueryInterface(
        uia.IUIAutomationValuePattern
    )
    return edit, value.CurrentValue.removesuffix("\n")


def sent(root, message, *, require_reply=False):
    user_row = False
    matched = False
    for group in controls(root, uia.UIA_GroupControlTypeId):
        classes = group.CurrentClassName.split()
        if "sand-virtual-transcript__row" in classes:
            user_row = group.CurrentName.startswith("You ")
        elif "sand-message" in classes:
            if matched:
                return (
                    not user_row
                    and group.CurrentName.startswith(BOT + " ")
                    and not group.CurrentIsOffscreen
                )
            if (
                user_row
                and group.CurrentName == "You " + message
                and not group.CurrentIsOffscreen
            ):
                if not require_reply:
                    return True
                matched = True
            user_row = False
    return False


def wait_for(recorder, condition, description):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        recorder.check()
        try:
            result = condition()
            if result:
                return result
        except COMError as error:
            if error.hresult != UIA_E_ELEMENTNOTAVAILABLE:
                raise
            log(f"UIA element expired while reading {description}")
        time.sleep(0.1)
    raise RuntimeError("Timed out waiting for " + description)


def sidebar(root):
    (bots,) = elements(
        root, uia.TreeScope_Descendants, uia.UIA_NamePropertyId, "Bot list"
    )
    return [
        b
        for b in controls(bots, uia.UIA_ButtonControlTypeId)
        if "sand-agent-item" in b.CurrentClassName.split()
    ]


def label(button):
    return button.CurrentName.removesuffix(", Working").removesuffix(
        ", Unread activity"
    )


def selected(root, name):
    active = [
        label(b)
        for b in sidebar(root)
        if "current=page" in b.CurrentAriaProperties.split(";")
    ]
    return active == [name] and heading(root) == (BOT if name == MAIN else name)


def select_start(root, recorder, name):
    (entry,) = [b for b in sidebar(root) if label(b) == name]
    log(f"setup DoDefaultAction {entry.CurrentName!r}")
    recorder.check()
    legacy(entry).DoDefaultAction()
    wait_for(recorder, lambda: selected(root, name), f"starting chat {name!r}")
    log(f"start={name!r} current=page heading={heading(root)!r}")


def ready_entry(root):
    entries = [b for b in sidebar(root) if label(b) == MAIN]
    if entries:
        (entry,) = entries
        if entry.CurrentName in (MAIN, MAIN + ", Unread activity"):
            return entry
    return None


def send(root, recorder, message, start=None):
    entry = wait_for(
        recorder, lambda: ready_entry(root), "idle Grok Bot sidebar button"
    )
    if start is not None and not selected(root, start):
        raise RuntimeError("Starting chat changed")
    target = legacy(entry)
    log(f"DoDefaultAction {entry.CurrentName!r} selected_before={heading(root) == BOT}")
    recorder.check()
    target.DoDefaultAction()
    wait_for(recorder, lambda: selected(root, MAIN), "Grok Bot selection and heading")
    edit, draft = composer(root)
    if draft or sent(root, message):
        raise RuntimeError("Draft present or duplicate prompt")
    editor = legacy(edit)
    if composer(root)[1] or not selected(root, MAIN):
        raise RuntimeError("Conversation or draft changed")
    log(
        f"heading={BOT!r} current=page draft=empty prior_match=false SetValue {message!r}"
    )
    recorder.check()
    editor.SetValue(message)
    wait_for(recorder, lambda: composer(root)[1] == message, "exact composer value")
    (button,) = [
        b
        for b in controls(root, uia.UIA_ButtonControlTypeId)
        if b.CurrentName in ("Send", "Send message")
    ]
    submit = legacy(button)
    if composer(root)[1] != message or not selected(root, MAIN):
        raise RuntimeError("Conversation or draft changed")
    log(f"readback=exact DoDefaultAction {button.CurrentName!r}")
    recorder.check()
    submit.DoDefaultAction()
    wait_for(
        recorder,
        lambda: sent(root, message) and not composer(root)[1],
        "visible You row",
    )
    if not selected(root, MAIN):
        raise RuntimeError("Unexpected conversation")
    log(f"heading={BOT!r} visible sand-message='You {message}' draft=empty")
    if start is not None:
        wait_for(
            recorder,
            lambda: sent(root, message, require_reply=True) and ready_entry(root),
            "Grok Bot reply and idle sidebar",
        )
        if not selected(root, MAIN):
            raise RuntimeError("Conversation changed during reply")
        log(f"reply_after={message!r} heading={BOT!r} current=page idle=true")


def check_window(hwnd, renderer):
    if user.IsIconic(hwnd) or user.IsZoomed(hwnd) or not user.IsWindowVisible(hwnd):
        raise RuntimeError("Need a visible, restored Grok Bot window")
    if not user.IsChild(hwnd, renderer) or not user.IsWindowVisible(renderer):
        raise RuntimeError("Grok renderer hidden. Leave an edge of the window exposed.")


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--send", type=int, choices=range(1, 6), default=0)
    mode.add_argument(
        "--switch-and-send", action="store_true", help="send 20 real prompts"
    )
    args = parser.parse_args()
    runs = 20 if args.switch_and_send else args.send
    root = None
    recorder = Recorder()
    try:
        if not runs:
            for _ in range(1000):
                recorder.pump()
                time.sleep(0.01)
            return
        if not recorder.start or process(recorder.start) in ("unknown", "Grok Bot.exe"):
            raise RuntimeError("Need an unrelated foreground window")
        (root,) = [
            e
            for e in elements(
                client.GetRootElement(),
                uia.TreeScope_Children,
                uia.UIA_NamePropertyId,
                BOT,
            )
            if e.CurrentClassName == "Chrome_WidgetWin_1"
            and process(e.CurrentNativeWindowHandle) == "Grok Bot.exe"
        ]
        hwnd = root.CurrentNativeWindowHandle
        (document,) = controls(root, uia.UIA_DocumentControlTypeId)
        renderer = client.RawViewWalker.GetParentElement(
            document
        ).CurrentNativeWindowHandle
        recorder.window = (hwnd, renderer)
        recorder.check()
        log(
            f"target={hwnd} renderer={renderer} pid={root.CurrentProcessId} pattern=IUIAutomationLegacyIAccessiblePattern"
        )
        starts = []
        if args.switch_and_send:
            starts = [label(b) for b in sidebar(root)]
            starts.remove(MAIN)
            if not starts or BOT in starts or len(set(starts)) != len(starts):
                raise RuntimeError(f"Missing or ambiguous starting chats: {starts!r}")
            log(f"rotation={starts!r}")
        for run in range(1, runs + 1):
            if run > 1 and not starts:
                time.sleep(3)
            recorder.check()
            log(
                f"run={run}/{runs} hwnd={user.GetForegroundWindow()} events={len(recorder.events)} restored=true renderer_visible=true"
            )
            start = starts[(run - 1) % len(starts)] if starts else None
            if start is not None:
                select_start(root, recorder, start)
            send(
                root, recorder, f"jarvis test {uuid.uuid4().hex[:10]}, reply ok", start
            )
            recorder.check()
    except Exception:
        if root is not None:
            log(f"sidebar={[b.CurrentName for b in sidebar(root)]!r}")
        raise
    finally:
        recorder.finish()
    recorder.check()
    log(f"PASS runs={runs} events=0")


if __name__ == "__main__":
    main()
