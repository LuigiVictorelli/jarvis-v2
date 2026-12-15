import argparse
import ctypes as ct
import logging
import time
import uuid
from _ctypes import COMError
from ctypes import wintypes as w
from datetime import datetime
from pathlib import Path
from typing import Any

import comtypes.client
import win32gui

logger = logging.getLogger(__name__)
uia: Any = comtypes.client.GetModule("UIAutomationCore.dll")
client: Any = comtypes.client.CreateObject(
    uia.CUIAutomation, interface=uia.IUIAutomation
)
user = ct.WinDLL("user32", use_last_error=True)
kernel = ct.WinDLL("kernel32", use_last_error=True)
kernel.OpenProcess.restype = w.HANDLE
user.GetForegroundWindow.restype = w.HWND
user.SetWinEventHook.restype = w.HANDLE
IAccessible: Any = comtypes.client.GetModule("oleacc.dll").IAccessible
OBJID_CLIENT = -4
ROLE_SYSTEM_DOCUMENT = 15
ROLE_SYSTEM_TEXT = 42
ROLE_SYSTEM_PUSHBUTTON = 43
GA_ROOT = 2
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ct.c_void_p(-4)
EVENT_SYSTEM_FOREGROUND = 3
UIA_E_ELEMENTNOTAVAILABLE = -2147220991
WinEventProc = ct.WINFUNCTYPE(
    None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD
)
BOT = "Grok Bot"
MAIN = "Grok Bot, Main Bot"
RENDERER_CLASS = "Chrome_RenderWidgetHostHWND"


def log(message):
    print(datetime.now().astimezone().isoformat(), message, flush=True)


def process_id(hwnd):
    pid = w.DWORD()
    user.GetWindowThreadProcessId(w.HWND(hwnd), ct.byref(pid))
    return pid.value


def process(hwnd):
    pid = process_id(hwnd)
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


class Guard:
    state = None
    window: tuple[int, int, int] | None = None
    document = None

    def __init__(self):
        self.start = user.GetForegroundWindow()

    def check(self):
        if self.window:
            hwnd, renderer, pid = self.window
            if not pid or process_id(hwnd) != pid or process_id(renderer) != pid:
                raise RuntimeError("Grok Bot window or renderer changed")
            if self.state:
                return check_window(hwnd, renderer, self.state, self.start)


class Recorder(Guard):
    def __init__(self, state=None):
        if not user.SetThreadDpiAwarenessContext(
            DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        ):
            raise ct.WinError(ct.get_last_error())
        self.state = state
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
        super().__init__()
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
        return super().check()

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


def msaa_document(renderer):
    document = ct.POINTER(IAccessible)()
    ct.oledll.oleacc.AccessibleObjectFromWindow(
        w.HWND(renderer), OBJID_CLIENT, ct.byref(IAccessible._iid_), ct.byref(document)
    )
    return document


class MSAAControl:
    def __init__(self, recorder, element):
        if not element.CurrentIsEnabled or element.CurrentIsOffscreen:
            raise RuntimeError("Control unavailable")
        self.control = wait_for(
            recorder,
            lambda: self.match(recorder.document, element),
            f"MSAA control {element.CurrentName!r}",
        )

    @staticmethod
    def match(document, element):
        rect = element.CurrentBoundingRectangle
        width, height = rect.right - rect.left, rect.bottom - rect.top
        location = (rect.left, rect.top, width, height)
        hit = document.accHitTest(rect.left + width // 2, rect.top + height // 2)
        role = (
            ROLE_SYSTEM_TEXT
            if element.CurrentControlType == uia.UIA_EditControlTypeId
            else ROLE_SYSTEM_PUSHBUTTON
        )
        while hit and hasattr(hit, "QueryInterface"):
            control = hit.QueryInterface(IAccessible)
            actual = control.accRole[0]
            if actual == ROLE_SYSTEM_DOCUMENT:
                break
            if actual == role:
                if (
                    control.accName[0] == element.CurrentName
                    and control.accLocation(0) == location
                ):
                    return control
                break
            hit = control.accParent
        return None

    def DoDefaultAction(self):
        self.control.accDoDefaultAction(0)

    def SetValue(self, message):
        self.control.accValue[0] = message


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


def sent(root, message, *, require_reply=False, previous=()):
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
                and (not previous or message_id(group) not in previous)
            ):
                if not require_reply:
                    return True
                matched = True
            user_row = False
    return False


def message_id(group):
    identity = tuple(group.GetRuntimeId())
    if not identity:
        raise RuntimeError("Missing message identity")
    return identity


def prior_messages(root, message):
    return {
        message_id(group)
        for group in controls(root, uia.UIA_GroupControlTypeId)
        if "sand-message" in group.CurrentClassName.split()
        and group.CurrentName == "You " + message
    }


def refresh(document):
    left, top, width, height = document.accLocation(0)
    document.accHitTest(left + width // 2, top + height // 2)


def wait_for(recorder, condition, description, *, interval=0.1, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        recorder.check()
        try:
            refresh(recorder.document)
            result = condition()
            if result:
                return result
        except COMError as error:
            if error.hresult != UIA_E_ELEMENTNOTAVAILABLE:
                raise
            log(f"UIA element expired while reading {description}")
        time.sleep(interval)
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
    MSAAControl(recorder, entry).DoDefaultAction()
    wait_for(recorder, lambda: selected(root, name), f"starting chat {name!r}")
    log(f"start={name!r} current=page heading={heading(root)!r}")


def ready_entry(root, name=MAIN):
    entries = [b for b in sidebar(root) if label(b) == name]
    if entries:
        (entry,) = entries
        if entry.CurrentName in (name, name + ", Unread activity"):
            return entry
    return None


def send(root, recorder, message, start=None, *, bot=BOT, allow_repeat=False):
    name = MAIN if bot == BOT else bot
    entry = wait_for(
        recorder, lambda: ready_entry(root, name), f"idle {name} sidebar button"
    )
    if start is not None and not selected(root, start):
        raise RuntimeError("Starting chat changed")
    target = MSAAControl(recorder, entry)
    log(f"DoDefaultAction {entry.CurrentName!r} selected_before={heading(root) == bot}")
    current = ready_entry(root, name)
    if not current or not client.CompareElements(entry, current):
        raise RuntimeError("Sidebar changed")
    recorder.check()
    target.DoDefaultAction()
    wait_for(recorder, lambda: selected(root, name), f"{bot} selection and heading")
    edit, draft = composer(root)
    if draft:
        raise RuntimeError("Draft present")
    previous = prior_messages(root, message)
    if previous and not allow_repeat:
        raise RuntimeError("Duplicate probe prompt")
    editor = MSAAControl(recorder, edit)
    if composer(root)[1] or not selected(root, name) or not ready_entry(root, name):
        raise RuntimeError("Conversation or draft changed")
    log(
        f"heading={bot!r} current=page draft=empty prior_match={str(bool(previous)).lower()} SetValue {message!r}"
    )
    recorder.check()
    editor.SetValue(message)
    wait_for(recorder, lambda: composer(root)[1] == message, "exact composer value")
    (button,) = [
        b
        for b in controls(root, uia.UIA_ButtonControlTypeId)
        if b.CurrentName in ("Send", "Send message")
    ]
    submit = MSAAControl(recorder, button)
    if composer(root)[1] != message or not selected(root, name):
        raise RuntimeError("Conversation or draft changed")
    log(f"readback=exact DoDefaultAction {button.CurrentName!r}")
    recorder.check()
    submit.DoDefaultAction()
    wait_for(
        recorder,
        lambda: sent(root, message, previous=previous) and not composer(root)[1],
        "visible You row",
    )
    if not selected(root, name):
        raise RuntimeError("Unexpected conversation")
    log(f"heading={bot!r} visible sand-message='You {message}' draft=empty")
    if start is not None:
        wait_for(
            recorder,
            lambda: sent(root, message, require_reply=True) and ready_entry(root, name),
            "Grok Bot reply and idle sidebar",
        )
        if not selected(root, name):
            raise RuntimeError("Conversation changed during reply")
        log(f"reply_after={message!r} heading={bot!r} current=page idle=true")
    return previous


def bounds(hwnd):
    rect = w.RECT()
    if not user.GetWindowRect(hwnd, ct.byref(rect)):
        raise ct.WinError(ct.get_last_error())
    return rect.left, rect.top, rect.right, rect.bottom


def check_window(hwnd, renderer, state, foreground):
    if state == "minimized":
        if not user.IsIconic(hwnd):
            raise RuntimeError("Need a minimized Grok Bot window")
        return f"minimized=true IsIconic=1 renderer_visible={user.IsWindowVisible(renderer)}"
    if user.IsIconic(hwnd) or user.IsZoomed(hwnd) or not user.IsWindowVisible(hwnd):
        raise RuntimeError("Need a visible, restored Grok Bot window")
    if state == "covered":
        outer = bounds(foreground)
        inner = bounds(hwnd)
        left, top, right, bottom = outer
        x1, y1, x2, y2 = inner
        if not (left <= x1 < x2 <= right and top <= y1 < y2 <= bottom):
            raise RuntimeError("Grok Bot extends outside the foreground window")
        for px in (x1, (x1 + x2) // 2, x2 - 1):
            for py in (y1, (y1 + y2) // 2, y2 - 1):
                hit = user.WindowFromPoint(w.POINT(px, py))
                if user.GetAncestor(hit, GA_ROOT) != foreground:
                    raise RuntimeError("Foreground window does not cover Grok Bot")
        return f"covered=true foreground={outer} grok={inner} foreground_hits=9/9"
    return f"restored=true renderer_visible={user.IsWindowVisible(renderer)}"


def document_renderer(documents):
    if len(documents) != 1:
        raise RuntimeError(f"Expected one Grok Bot UIA document, got {len(documents)}")
    parent = client.RawViewWalker.GetParentElement(documents[0])
    return parent.CurrentNativeWindowHandle


def connect(recorder):
    if not recorder.start:
        raise RuntimeError("No foreground window")
    if recorder.state and process(recorder.start) in ("unknown", "Grok Bot.exe"):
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
    documents = controls(root, uia.UIA_DocumentControlTypeId)
    if documents:
        renderer = document_renderer(documents)
    else:
        logger.info("Grok Bot hwnd=%s documents=0, looking up native renderer", hwnd)
        renderer = win32gui.FindWindowEx(hwnd, 0, RENDERER_CLASS, None)
        if not renderer or win32gui.FindWindowEx(hwnd, renderer, RENDERER_CLASS, None):
            raise RuntimeError("Missing or ambiguous Grok Bot renderer")
    pid = root.CurrentProcessId
    recorder.window = (hwnd, renderer, pid)
    recorder.check()
    recorder.document = msaa_document(renderer)
    if not documents:
        documents = wait_for(
            recorder,
            lambda: controls(root, uia.UIA_DocumentControlTypeId),
            "Grok Bot UIA document",
        )
        if document_renderer(documents) != renderer:
            raise RuntimeError("Grok Bot document belongs to a different renderer")
    log(
        f"target={hwnd} renderer={renderer} pid={pid} "
        "pattern=IAccessible.accDoDefaultAction/accValue refresh=accHitTest "
        f"renderer_visible={user.IsWindowVisible(renderer)}"
    )
    return root


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--send", type=int, choices=range(1, 6), default=0)
    mode.add_argument(
        "--switch-and-send", action="store_true", help="send 20 real prompts"
    )
    parser.add_argument(
        "--window", choices=("restored", "covered", "minimized"), default="restored"
    )
    args = parser.parse_args()
    if args.window == "minimized" and not args.switch_and_send:
        parser.error("Minimized mode requires a verified switch from another chat")
    runs = 20 if args.switch_and_send else args.send
    root = None
    recorder = Recorder(args.window)
    try:
        if not runs:
            for _ in range(1000):
                recorder.pump()
                time.sleep(0.01)
            return
        root = connect(recorder)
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
            state = recorder.check()
            log(
                f"run={run}/{runs} hwnd={user.GetForegroundWindow()} events={len(recorder.events)} {state}"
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
