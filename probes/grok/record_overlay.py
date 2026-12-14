"""Record one live Grok Bot overlay exchange under the independent witness."""

import argparse
import ctypes as ct
import hashlib
import json
import time
import uuid
from ctypes import wintypes as w
from pathlib import Path

import send
import win32api
import win32con
import win32gui
from overlay import render
from overlay_check import (
    STATES,
    check_image,
    check_reply,
    check_state,
    contains,
    require,
)
from PIL import Image, ImageGrab
from send import log
from show_reply import show_reply
from window_state import keyboard, snapshot


class Recorder(send.Recorder):
    def __init__(self):
        super().__init__()
        self.initial = keyboard()

    def check(self):
        super().check()
        require(keyboard() == self.initial, "Active window or keyboard focus changed")

    def watch(self, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.check()
            time.sleep(0.01)
        self.check()


def reference_pixels(body, window):
    gdi = ct.WinDLL("gdi32", use_last_error=True)
    gdi.GetCurrentObject.restype = w.HBITMAP
    with render(body, window["work"], window["dpi"]) as (dc, _, size):
        bitmap = gdi.GetCurrentObject(w.HDC(dc), win32con.OBJ_BITMAP)
        pixels = ct.create_string_buffer(size[0] * size[1] * 4)
        count = gdi.GetBitmapBits(w.HBITMAP(bitmap), len(pixels), pixels)
        require(count == len(pixels), "Failed to read the complete reply bitmap")
        return Image.frombytes("RGB", size, pixels.raw, "raw", "BGRX").tobytes()


def exercise(recorder, pid, rect):
    left, top, right, bottom = rect
    point = ((left + right) // 2, (top + bottom) // 2)
    original = win32api.GetCursorPos()

    def guard():
        recorder.check()
        require(
            send.process_id(recorder.start) == pid
            and win32gui.GetWindowText(recorder.start) == "Jarvis input test"
            and keyboard() == (recorder.start, recorder.start)
            and win32api.GetCursorPos() == point
            and win32gui.WindowFromPoint(point) == recorder.start,
            "Input target changed or overlay intercepted the click",
        )

    try:
        win32api.SetCursorPos(point)
        guard()
        win32api.mouse_event(
            win32con.MOUSEEVENTF_LEFTDOWN | win32con.MOUSEEVENTF_LEFTUP, 0, 0
        )
        for key in (win32con.VK_F23, win32con.VK_F24):
            guard()
            win32api.keybd_event(key, 0, 0)
            win32api.keybd_event(key, 0, win32con.KEYEVENTF_KEYUP)
    finally:
        if win32api.GetCursorPos() == point:
            win32api.SetCursorPos(original)


def exchange(root, recorder, window, args):
    state = args.state
    check_state(state, window)
    if state != "front":
        require(
            recorder.start == args.receiver
            and send.process_id(args.receiver) == args.witness
            and win32gui.GetWindowText(args.receiver) == "Jarvis input test",
            "The disposable input target must already have focus",
        )
    topic = ("rain", "moss", "clouds", "waves", "snow", "stars")[STATES.index(state)]
    code = uuid.uuid4().hex[:8]
    prompt = f"Three short lines about {topic}. End line 3 with {code}"
    send.send(root, recorder, prompt)
    with show_reply(root, recorder, window, prompt) as (result, hwnd):
        log("reply=" + json.dumps(result._asdict()))
        check_reply(result.body, result.group, code)
        recorder.watch(0.3)
        rect = win32gui.GetWindowRect(hwnd)
        require(
            win32gui.IsWindowVisible(hwnd) and contains(window["work"], rect),
            "Overlay is hidden or offscreen",
        )
        if state != "front":
            require(
                contains(window["foreground_frame"], rect),
                "Overlay extends outside the input test app",
            )
        expected = reference_pixels(result.body, window)
        shown = {
            "hwnd": hwnd,
            "bounds": rect,
            "body": result.body,
            "rgb_sha256": hashlib.sha256(expected).hexdigest(),
        }
        log("shown=" + json.dumps(shown))
        recorder.watch(0.2)
        path = args.directory / "overlay.png"
        screen = ImageGrab.grab(
            bbox=rect, include_layered_windows=True, all_screens=True
        )
        require(
            screen.tobytes() == expected, "Desktop pixels differ from the full reply"
        )
        screen.save(path)
        log("screen_sha256=" + check_image(path, rect, shown["rgb_sha256"]))
        if state != "front":
            exercise(recorder, args.witness, rect)
        recorder.watch(3)
        require(
            win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowRect(hwnd) == rect,
            "Overlay disappeared during the test",
        )
    require(not win32gui.IsWindow(hwnd), "Overlay window still exists")
    log(f"closed={hwnd}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, choices=STATES)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--receiver", required=True, type=int)
    parser.add_argument("--witness", required=True, type=int)
    args = parser.parse_args()
    recorder = Recorder()
    try:
        root = send.connect(recorder)
        target = root.CurrentNativeWindowHandle
        before = snapshot(target)
        log("before=" + json.dumps(before))
        try:
            exchange(root, recorder, before, args)
            recorder.watch(0.5)
        finally:
            after = snapshot(target)
            log("after=" + json.dumps(after))
        require(before == after, "Grok Bot window changed")
    finally:
        recorder.finish()
    recorder.check()
    log(f"PASS overlay={args.state}")


if __name__ == "__main__":
    main()
