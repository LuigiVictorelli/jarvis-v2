import hashlib
import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import win32con
from PIL import Image, ImageDraw, ImageFont

from probes.grok.overlay_check import STATES, check_state, verify

GROK = Path(__file__).parents[1] / "probes" / "grok"


def previous_window(state):
    log = (GROK / "windows" / state / "runs.log").read_text(encoding="utf-8-sig")
    window = json.loads(log.split(" before=", 1)[1].splitlines()[0])
    window.update(
        active=window["foreground"], focus=window["foreground"], work=window["screen"]
    )
    return window


@pytest.mark.parametrize("state", STATES)
def test_state_requires_the_corresponding_placement_and_coverage(state):
    window = previous_window(state)
    check_state(state, window)
    for other in set(STATES) - {state}:
        with pytest.raises(ValueError):
            check_state(other, window)


@pytest.fixture
def recording(tmp_path):
    window = previous_window("covered")
    handle = window["foreground"]
    prompt = "Three short lines about clouds. End line 3 with 1234abcd"
    body = "First line\nSecond line\nThird line 1234abcd"
    screenshot = tmp_path / "overlay.png"
    image = Image.new("RGB", (300, 160), "#15181b")
    draw = ImageDraw.Draw(image)
    draw.multiline_text(
        (20, 12),
        "Grok Bot\n" + body,
        fill="white",
        spacing=10,
        font=ImageFont.truetype("segoeui.ttf", 18),
    )
    image.save(screenshot)
    digest = hashlib.sha256(screenshot.read_bytes()).hexdigest()
    expected = hashlib.sha256(image.tobytes()).hexdigest()
    shown = {
        "bounds": [100, 100, 400, 260],
        "hwnd": 11,
        "body": body,
        "rgb_sha256": expected,
    }
    reply = {"body": body, "group": "Grok Bot " + body.replace("\n", " ")}
    start = f"hook installed global out-of-context hwnd={handle} exe=test"
    stop = f"hook stopped events=0 hwnd={handle} exe=test"

    def save(name, events):
        log = "".join(
            f"2026-12-14T09:00:{second:02d}+00:00 {message}\n"
            for second, message in events
        )
        (tmp_path / name).write_text(log, encoding="utf-8")

    save(
        "runs.log",
        [
            (1, start),
            (2, f"target={window['target']} renderer=2 pid=3"),
            (3, "before=" + json.dumps(window)),
            (
                4,
                f"heading='Grok Bot' current=page draft=empty prior_match=false SetValue {prompt!r}",
            ),
            (5, "readback=exact DoDefaultAction 'Send message'"),
            (6, f"heading='Grok Bot' visible sand-message='You {prompt}' draft=empty"),
            (7, "reply=" + json.dumps(reply)),
            (8, "shown=" + json.dumps(shown)),
            (9, "screen_sha256=" + digest),
            (17, "closed=11"),
            (18, "after=" + json.dumps(window)),
            (20, stop),
            (21, "PASS overlay=covered"),
        ],
    )
    actions = [
        "down Left 250 180",
        "up Left 250 180",
        "keydown F23",
        "keyup F23",
        "keydown F24",
        "keyup F24",
    ]
    save(
        "witness.log",
        [
            (0, "tick=1 " + start + " focus=armed"),
            *(
                (i, f"tick={i} received {action} hwnd={handle} pid=42 exe=test")
                for i, action in enumerate(actions, 10)
            ),
            (22, "tick=22 " + stop + " focus=0"),
        ],
    )
    return tmp_path


def test_complete_offline_recording(recording):
    assert verify(recording, "covered").endswith("1234abcd")


@pytest.mark.parametrize(
    ("name", "before", "wrong"),
    [
        ("runs", "First line\\nSecond line", "First line Second line"),
        ("runs", "Third line 1234abcd", "Third line"),
        ("runs", "readback=exact", "readback=wrong"),
        ("runs", "Grok Bot' current=page", "Other' current=page"),
        ("runs", '"flags": 0', '"flags": 2'),
        ("runs", '"focus": 9568946', '"focus": 1234'),
        ("runs", '"previous": 592044', '"previous": 234'),
        ("runs", '"rgb_sha256": "', '"rgb_sha256": "wrong'),
        ("runs", "closed=11", "closed=12"),
        ("runs", "events=0", "events=1"),
        ("witness", "focus=armed", "focus=off"),
        ("witness", "tick=22", "tick=22 EVENT_OBJECT_FOCUS"),
        ("witness", "tick=22", "tick=22 EVENT_SYSTEM_FOREGROUND"),
        ("witness", "focus=0", "focus=1"),
        ("witness", "down Left 250", "down Left 10"),
        ("witness", "received keyup F23", "dropped keyup F23"),
        ("witness", "keyup F24 hwnd=9568946", "keyup F24 hwnd=111"),
        ("witness", "00:15+", "00:18+"),
    ],
)
def test_rejects_bad_evidence(recording, name, before, wrong):
    path = recording / (name + ".log")
    log = path.read_text(encoding="utf-8")
    assert before in log
    path.write_text(log.replace(before, wrong, 1), encoding="utf-8")
    with pytest.raises(ValueError):
        verify(recording, "covered")


def test_rejects_replaced_screenshot(recording):
    Image.new("RGB", (300, 160)).save(recording / "overlay.png")
    with pytest.raises(ValueError):
        verify(recording, "covered")


@pytest.mark.parametrize("failure", ["process", "point", "focus", "after-click", None])
def test_no_input_to_another_window(monkeypatch, failure):
    cursor = [(0, 0)]
    calls = []
    receiver = SimpleNamespace(start=10, check=lambda: None)

    def keyboard():
        lost = failure == "focus" or (failure == "after-click" and calls)
        return (10, 20) if lost else (10, 10)

    modules = {
        "win32api": SimpleNamespace(
            GetCursorPos=lambda: cursor[-1],
            SetCursorPos=cursor.append,
            mouse_event=lambda *args: calls.append("click"),
            keybd_event=lambda key, _, flags: calls.append((key, flags)),
        ),
        "win32gui": SimpleNamespace(
            GetWindowText=lambda _: "Jarvis input test",
            WindowFromPoint=lambda _: 20 if failure == "point" else 10,
        ),
        "send": SimpleNamespace(
            Recorder=object,
            log=None,
            process_id=lambda _: 22 if failure == "process" else 11,
        ),
        "show_reply": SimpleNamespace(show_reply=None),
        "window_state": SimpleNamespace(keyboard=keyboard, snapshot=None),
        "overlay": SimpleNamespace(render=None),
    }
    monkeypatch.syspath_prepend(str(GROK))
    for name, stub in modules.items():
        monkeypatch.setitem(sys.modules, name, stub)
    exercise = runpy.run_path(str(GROK / "record_overlay.py"))["exercise"]
    if failure:
        with pytest.raises(ValueError):
            exercise(receiver, 11, (40, 40, 120, 120))
        assert calls == (["click"] if failure == "after-click" else [])
    else:
        exercise(receiver, 11, (40, 40, 120, 120))
        assert calls == [
            "click",
            (win32con.VK_F23, 0),
            (win32con.VK_F23, win32con.KEYEVENTF_KEYUP),
            (win32con.VK_F24, 0),
            (win32con.VK_F24, win32con.KEYEVENTF_KEYUP),
        ]
    assert cursor[-1] == (0, 0)
