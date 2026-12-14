"""Validate one live overlay recording or a complete matrix without a desktop."""

import argparse
import ctypes as ct
import hashlib
import json
import re
from ctypes import wintypes as w
from datetime import datetime
from pathlib import Path

import numpy as np
import win32con
from PIL import Image

if __package__:
    from .overlay import render
else:
    from overlay import render

STATES = ("front", "partial", "covered", "maximized", "minimized", "secondary")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def contains(outer, inner):
    x, y, right, bottom = outer
    a, b, c, d = inner
    return x <= a < c <= right and y <= b < d <= bottom


def check_state(state, window):
    require(
        {
            "bounds",
            "normal",
            "flags",
            "previous",
            "next",
            "visible_above",
            "monitor",
            "work",
            "screen",
            "dpi",
            "foreground_frame",
        }
        <= window.keys(),
        "Missing window snapshot fields",
    )
    target, front = window["target"], window["foreground"]
    require(state in STATES and target and front, "Missing window or unknown state")
    require(
        window["active"] == window["focus_root"] == front and window["focus"],
        "Missing or inconsistent keyboard focus",
    )
    require(
        window["minimized"] == (state == "minimized")
        and window["maximized"] == (state == "maximized")
        and window["show"] == {"minimized": 2, "maximized": 3}.get(state, 1),
        "Window placement does not match the requested state",
    )
    require(
        window["primary"] == (state != "secondary")
        and contains(window["screen"], window["work"]),
        "Wrong monitor",
    )
    if state == "secondary":
        require(contains(window["screen"], window["bounds"]), "Window spans monitors")
    require((target == front) == (state == "front"), "Wrong foreground app")
    if state != "front":
        require(
            front in window["visible_above"] and front == window["focus"],
            "Input receiver must be focused above Grok Bot",
        )
    if state == "minimized":
        require(
            window["frame"] is None and not window["hits"], "Visible minimized frame"
        )
        return
    hits = window["hits"]
    require(len(hits) == 9, "Missing frame samples")
    if state == "partial":
        require(set(hits) == {target, front}, "Expected a partly covered window")
    else:
        require(set(hits) == {front}, "Unexpected window over the frame")
        require(contains(window["foreground_frame"], window["frame"]), "Exposed edge")


def check_reply(body, group, code):
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    require(
        len(lines) == 3
        and all(any(c.isalpha() for c in line) for line in lines)
        and lines[-1].rstrip(".!").endswith(code),
        "Expected three text lines ending in the new prompt code",
    )
    require(group.split() == ["Grok", "Bot", *body.split()], "Incomplete message body")


def reference_image(body, window):
    gdi = ct.WinDLL("gdi32", use_last_error=True)
    gdi.GetCurrentObject.restype = w.HBITMAP
    with render(body, window["work"], window["dpi"]) as (dc, _, size):
        bitmap = gdi.GetCurrentObject(w.HDC(dc), win32con.OBJ_BITMAP)
        pixels = ct.create_string_buffer(size[0] * size[1] * 4)
        count = gdi.GetBitmapBits(w.HBITMAP(bitmap), len(pixels), pixels)
        require(count == len(pixels), "Failed to read the complete reply bitmap")
        return Image.frombytes("RGB", size, pixels.raw, "raw", "BGRX")


def check_image(path, rect, expected):
    left, top, right, bottom = rect
    with Image.open(path) as image:
        require(
            image.format == "PNG" and image.size == (right - left, bottom - top),
            "Wrong screenshot dimensions",
        )
        require(
            hashlib.sha256(image.convert("RGB").tobytes()).hexdigest() == expected,
            "Visible pixels differ from the rendered reply",
        )
        gray = np.asarray(image.convert("L"))
        ink = (gray > 185).sum(axis=1) >= 5
        bands = re.findall("1+", "".join("1" if row else "0" for row in ink))
        require(
            sum(len(band) >= 7 for band in bands) >= 4, "Missing header or reply rows"
        )
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_log(path):
    entries = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        stamp, message = line.split(" ", 1)
        when = datetime.fromisoformat(stamp)
        require(
            when.tzinfo and (not entries or when >= entries[-1][0]), "Invalid timeline"
        )
        require(
            "EVENT_SYSTEM_FOREGROUND" not in message
            and "EVENT_OBJECT_FOCUS" not in message,
            "Foreground or focus changed",
        )
        entries.append((when, message))
    return entries


def check_recording(directory, state):
    run = read_log(directory / "runs.log")
    witness = read_log(directory / "witness.log")

    def one(prefix):
        matches = [
            (stamp, line[len(prefix) :])
            for stamp, line in run
            if line.startswith(prefix)
        ]
        require(
            len(matches) == 1, f"Expected one {prefix!r} record, found {len(matches)}"
        )
        return matches[0]

    start, raw = one("before=")
    window = json.loads(raw)
    end, after = one("after=")
    check_state(state, window)
    require(window == json.loads(after), "Grok Bot window changed")
    front = window["foreground"]
    require(
        witness[0][0] <= run[0][0] <= start < end <= run[-1][0] <= witness[-1][0]
        and "focus=armed" in witness[0][1]
        and witness[-1][1].endswith(" focus=0")
        and run[-1][1] == f"PASS overlay={state}"
        and f"target={window['target']} " in run[1][1],
        "Missing or incomplete recording",
    )
    for first, last in ((witness[0], witness[-1]), (run[0], run[-2])):
        require(
            "hook installed global out-of-context" in first[1]
            and "hook stopped events=0 " in last[1]
            and all(f"hwnd={front} " in entry[1] for entry in (first, last)),
            "Hook missing, interrupted or watching another app",
        )

    wrote, quoted = one(
        "heading='Grok Bot' current=page draft=empty prior_match=false SetValue "
    )
    prompt = quoted[1:-1]
    match = re.fullmatch(
        r"Three short lines about [a-z]+\. End line 3 with ([0-9a-f]{8})", prompt
    )
    if not match or quoted != repr(prompt):
        raise ValueError("Unexpected test prompt")
    submit, button = one("readback=exact DoDefaultAction ")
    sent, _ = one(f"heading='Grok Bot' visible sand-message='You {prompt}' draft=empty")
    require(
        button in ("'Send'", "'Send message'")
        and sum("SetValue " in line for _, line in run) == 1,
        "Ambiguous delivery",
    )
    replied, data = one("reply=")
    reply = json.loads(data)
    check_reply(reply["body"], reply["group"], match[1])
    visible, data = one("shown=")
    shown = json.loads(data)
    captured, digest = one("screen_sha256=")
    closed, handle = one("closed=")
    require(
        start < wrote < submit < sent < replied <= visible < captured < closed <= end,
        "Overlay evidence outside the live exchange",
    )
    rect = shown["bounds"]
    require(
        shown["body"] == reply["body"]
        and handle == str(shown["hwnd"])
        and contains(window["work"], rect)
        and shown["hwnd"] not in (0, front, window["target"]),
        "Wrong or offscreen overlay",
    )
    require(
        check_image(directory / "overlay.png", rect, shown["rgb_sha256"]) == digest,
        "Screenshot changed",
    )
    received = [
        (stamp, line.split(" received ")[1])
        for stamp, line in witness
        if " received " in line
    ]
    expected = []
    if state != "front":
        x, y = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
        require(
            contains(window["foreground_frame"], rect),
            "Input receiver does not cover the overlay",
        )
        expected = [
            f"down Left {x} {y}",
            f"up Left {x} {y}",
            "keydown F23",
            "keyup F23",
            "keydown F24",
            "keyup F24",
        ]
    require(len(received) == len(expected), "Missing or extra input")
    for (when, event), action in zip(received, expected, strict=True):
        require(
            visible < when < closed and event.startswith(f"{action} hwnd={front} "),
            "Input missed the focused app or arrived outside the overlay interval",
        )
    return prompt, window, shown


def verify(directory, state):
    prompt, window, shown = check_recording(directory, state)
    pixels = reference_image(shown["body"], window).tobytes()
    require(
        hashlib.sha256(pixels).hexdigest() == shown["rgb_sha256"],
        "Screenshot does not show the logged reply",
    )
    return prompt


def verify_matrix(directory):
    codes = set()
    for state in STATES:
        prompt = verify(directory / state, state)
        code = prompt.split()[-1]
        require(code not in codes, "Reused prompt code")
        codes.add(code)
        print(f"PASS {state} foreground=0 focus=0")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--state", choices=STATES)
    args = parser.parse_args()
    if args.state:
        verify(args.directory, args.state)
        print(f"PASS {args.state}")
        return
    verify_matrix(args.directory)


if __name__ == "__main__":
    main()
