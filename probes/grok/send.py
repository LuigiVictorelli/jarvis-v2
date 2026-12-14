import argparse
import ctypes as ct
import time
import uuid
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
WinEventProc = ct.WINFUNCTYPE(
    None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD
)
BOT = "Grok Bot"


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
    (head,) = elements(
        root,
        uia.TreeScope_Descendants,
        uia.UIA_AutomationIdPropertyId,
        "sand-conversation-heading",
    )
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


def sent(root, message):
    user_row = False
    for group in controls(root, uia.UIA_GroupControlTypeId):
        classes = group.CurrentClassName.split()
        if "sand-virtual-transcript__row" in classes:
            user_row = group.CurrentName.startswith("You ")
        elif "sand-message" in classes:
            if (
                user_row
                and group.CurrentName == "You " + message
                and not group.CurrentIsOffscreen
            ):
                return True
            user_row = False
    return False


def wait_for(recorder, condition, description):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        recorder.check()
        result = condition()
        if result:
            return result
        time.sleep(0.1)
    raise RuntimeError("Timed out waiting for " + description)


def ready_entry(root):
    entries = [
        b
        for b in controls(root, uia.UIA_ButtonControlTypeId)
        if "sand-agent-item" in b.CurrentClassName.split()
        and b.CurrentName
        in ("Grok Bot, Main Bot", "Grok Bot, Main Bot, Unread activity")
    ]
    if not entries:
        return None
    (entry,) = entries
    return entry


def send(root, recorder, message):
    entry = wait_for(recorder, lambda: ready_entry(root), "idle Grok Bot sidebar button")
    sidebar = legacy(entry)
    log(f"DoDefaultAction {entry.CurrentName!r} selected_before={heading(root) == BOT}")
    recorder.check()
    sidebar.DoDefaultAction()
    wait_for(recorder, lambda: heading(root) == BOT, "Grok Bot heading")
    edit, draft = composer(root)
    if draft or sent(root, message):
        raise RuntimeError("Draft present or duplicate prompt")
    editor = legacy(edit)
    if heading(root) != BOT or composer(root)[1]:
        raise RuntimeError("Conversation or draft changed")
    log(f"heading={BOT!r} draft=empty prior_match=false SetValue {message!r}")
    recorder.check()
    editor.SetValue(message)
    wait_for(recorder, lambda: composer(root)[1] == message, "exact composer value")
    (button,) = [
        b
        for b in controls(root, uia.UIA_ButtonControlTypeId)
        if b.CurrentName in ("Send", "Send message")
    ]
    submit = legacy(button)
    if heading(root) != BOT or composer(root)[1] != message:
        raise RuntimeError("Conversation or draft changed")
    log(f"readback=exact DoDefaultAction {button.CurrentName!r}")
    recorder.check()
    submit.DoDefaultAction()
    wait_for(
        recorder,
        lambda: sent(root, message) and not composer(root)[1],
        "visible You row",
    )
    if heading(root) != BOT:
        raise RuntimeError("Unexpected conversation")
    log(f"heading={BOT!r} visible sand-message='You {message}' draft=empty")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--send", type=int, choices=range(1, 6), default=0)
    args = parser.parse_args()
    recorder = Recorder()
    try:
        if not args.send:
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
        if user.IsIconic(hwnd) or not user.IsWindowVisible(hwnd):
            raise RuntimeError("Need a visible, restored Grok Bot window")
        log(
            f"target={hwnd} pid={root.CurrentProcessId} pattern=IUIAutomationLegacyIAccessiblePattern"
        )
        for run in range(1, args.send + 1):
            if run > 1:
                time.sleep(3)
            recorder.check()
            log(
                f"run={run}/{args.send} hwnd={user.GetForegroundWindow()} events={len(recorder.events)}"
            )
            send(root, recorder, f"jarvis test {uuid.uuid4().hex[:6]}, reply ok")
    finally:
        recorder.finish()
    recorder.check()
    log(f"PASS runs={args.send} events=0")


if __name__ == "__main__":
    main()
