import itertools
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

GROK = Path(__file__).parents[1] / "probes" / "grok"
SERIES = ["switch", "covered", "minimized"]
STATES = ["front", "partial", "covered", "maximized", "minimized", "secondary"]
MATRIX = [f"windows/{state}" for state in STATES]


@pytest.mark.parametrize("series", SERIES)
def test_switch_deliveries(series):
    log = (GROK / series / "runs.log").read_text(encoding="utf-8-sig")
    starts = ["samwise", "Claudia", "Renfield", "Renfield (old)", "Jarvis"]
    runs = re.split(r"(?m)^(?=\S+ run=)", log)[1:]
    assert len(runs) == 20
    prompts = set()
    for number, run in enumerate(runs, 1):
        start = starts[(number - 1) % len(starts)]
        assert f"run={number}/20 " in run
        assert "events=0 " in run.splitlines()[0]
        if series == "covered":
            assert "covered=true" in run and "foreground_hits=9/9" in run
            outer, inner = re.findall(r"(?:foreground|grok)=\(([^)]+)\)", run)
            left, top, right, bottom = map(int, outer.split(","))
            x1, y1, x2, y2 = map(int, inner.split(","))
            assert left <= x1 < x2 <= right and top <= y1 < y2 <= bottom
        elif series == "minimized":
            assert "minimized=true IsIconic=1 renderer_visible=0" in run
        else:
            assert re.search(r"restored=true renderer_visible=(?:true|1)\b", run)
        (prompt,) = re.findall(r"SetValue '(jarvis test [0-9a-f]+, reply ok)'", run)
        assert prompt not in prompts
        prompts.add(prompt)
        steps = [
            f"start={start!r} current=page heading={start!r}",
            "selected_before=False",
            f"heading='Grok Bot' current=page draft=empty prior_match=false SetValue '{prompt}'",
            "readback=exact DoDefaultAction 'Send message'",
            f"heading='Grok Bot' visible sand-message='You {prompt}' draft=empty",
            f"reply_after='{prompt}' heading='Grok Bot' current=page idle=true",
        ]
        assert run.count("SetValue ") == run.count("readback=exact ") == 1
        positions = [run.index(step) for step in steps]
        assert positions == sorted(positions)
    assert log.rstrip().endswith("PASS runs=20 events=0")


@pytest.mark.parametrize("series", [*SERIES, "replies", *MATRIX])
def test_continuous_foreground_coverage(series):
    proof = GROK / series
    sender = (proof / "runs.log").read_text(encoding="utf-8-sig").splitlines()
    witness = (proof / "witness.log").read_text(encoding="utf-8-sig").splitlines()
    (hwnd,) = set(re.findall(r"hwnd=(\d+)", "\n".join(sender + witness)))
    assert hwnd != "0"
    (target,) = re.findall(r"target=(\d+)", sender[1])
    assert (target == hwnd) == (series == "windows/front")

    def times(lines):
        assert "hook installed global out-of-context" in lines[0]
        assert not any("EVENT_SYSTEM_FOREGROUND" in line for line in lines)
        stamps = [datetime.fromisoformat(line.split()[0]) for line in lines]
        assert stamps == sorted(stamps)
        return stamps

    assert "hook stopped events=0 " in sender[-2]
    assert "hook stopped events=0 " in witness[-1]
    outer, inner = times(witness), times(sender)
    assert outer[0] <= inner[0] < inner[-1] <= outer[-1]


def timestamp(line):
    return datetime.fromisoformat(line.split()[0])


def test_distinct_exchanges():
    records = "\n".join(
        (GROK / series / "runs.log").read_text(encoding="utf-8-sig")
        for series in MATRIX
    )
    prompts = re.findall(r"SetValue 'jarvis test ([0-9a-f]{10}),", records)
    memos = re.findall(r"reply=voice group='Grok Bot voice memo' id=(.+)", records)
    assert len(prompts) == len(set(prompts)) == 24
    assert len(memos) == len(set(memos)) == 12
    assert records.count("DoDefaultAction 'Play voice memo'") == len(memos)
    interrupted = (GROK / "windows/interrupted/runs.log").read_text(
        encoding="utf-8-sig"
    )
    (previous,) = re.findall(
        r"reply=voice group='Grok Bot voice memo' id=(.+)", interrupted
    )
    assert previous not in memos


def check_window(state, sender, runs):
    window = None
    for run in runs:
        (before,) = re.findall(r"(?m)^\S+ before=(.+)", run)
        (after,) = re.findall(r"(?m)^\S+ after=(.+)", run)
        assert (
            run.index("before=")
            < run.index("DoDefaultAction ")
            < run.index("SetValue ")
        )
        assert run.index("reply=") < run.index("after=") < run.index("complete=")
        if window is None:
            window = json.loads(before)
        assert json.loads(before) == window == json.loads(after)
        assert f"hwnd={window['foreground']} " in run
    assert window is not None
    assert {"bounds", "normal", "flags", "previous", "next"} <= window.keys()
    for box in (window["bounds"], window["normal"]):
        left, top, right, bottom = box
        assert left < right and top < bottom
    target = window["target"]
    front = window["foreground"]
    assert f"target={target} " in sender
    assert window["focus_root"] == front
    assert window["minimized"] == (state == "minimized")
    assert window["maximized"] == (state == "maximized")
    assert window["show"] == {"maximized": 3, "minimized": 2}.get(state, 1)
    assert (front in window["visible_above"]) == (state != "front")
    if state == "minimized":
        assert window["frame"] is None and window["hits"] == []
        return
    hits = window["hits"]
    assert len(hits) == 9
    if state == "front":
        assert front == target and set(hits) == {target}
    elif state == "partial":
        assert set(hits) == {front, target}
    else:
        assert set(hits) == {front}
        left, top, right, bottom = window["foreground_frame"]
        x1, y1, x2, y2 = window["frame"]
        assert left <= x1 < x2 <= right and top <= y1 < y2 <= bottom
    if state == "secondary":
        assert not window["primary"] and window["monitor"] == r"\\.\DISPLAY1"
        left, top, right, bottom = window["screen"]
        assert (left, right, bottom - top) == (-1920, 0, 1080)
        x1, y1, x2, y2 = window["bounds"]
        assert left <= x1 < x2 <= right and top <= y1 < y2 <= bottom
    else:
        assert window["primary"] and window["monitor"] == r"\\.\DISPLAY2"


@pytest.mark.parametrize("series", ["replies", *MATRIX])
def test_replies(series):
    proof = GROK / series
    count = 10 if series == "replies" else 4
    sender = (proof / "runs.log").read_text(encoding="utf-8-sig")
    runs = re.split(r"(?m)^(?=\S+ run=)", sender)[1:]
    assert len(runs) == count
    if series != "replies":
        check_window(proof.name, sender, runs)
    prompts = set()
    memos = set()
    windows = []
    for n, run in enumerate(runs, 1):
        assert f"run={n}/{count} " in run
        assert "events=0" in run.splitlines()[0]
        assert f"complete={n}" in run
        if series == "replies":
            assert "events=0 minimized=true IsIconic=1" in run.splitlines()[0]
            assert f"complete={n} minimized=true IsIconic=1" in run
        assert run.count("SetValue ") == run.count("readback=exact ") == 1
        (prompt,) = re.findall(
            r"heading='Grok Bot' current=page draft=empty prior_match=false SetValue '(jarvis test [0-9a-f]+, [^']+)'",
            run,
        )
        assert prompt not in prompts
        prompts.add(prompt)
        assert run.count("reply=") == 1
        assert (
            run.index("SetValue ")
            < run.index("readback=exact DoDefaultAction 'Send message'")
            < run.index(f"visible sand-message='You {prompt}' draft=empty")
            < run.index("reply=")
        )
        if n % 2:
            assert prompt.endswith(", reply ok")
            assert "reply=text body='ok' group='Grok Bot ok'" in run
            assert "voice memo" not in run
            continue
        assert prompt.endswith(", reply with a voice memo saying testing one two three")
        (memo,) = re.findall(r"reply=voice group='Grok Bot voice memo' id=(.+)", run)
        if series != "replies":
            assert run.index("slider=absent") < run.index("after=")
        assert memo not in memos
        memos.add(memo)
        (play,) = re.findall(
            r"(?m)^(\S+) DoDefaultAction 'Play voice memo' speed=1x", run
        )
        (end,) = re.findall(
            r"(?m)^(\S+) player='Play voice memo' slider=absent",
            run,
        )
        samples = re.findall(
            r"(?m)^(\S+) player='Pause voice memo' position_ms=(\d+) duration_ms=(\d+)",
            run,
        )
        (duration,) = {int(length) for _, _, length in samples}
        positions = [int(position) for _, position, _ in samples]
        assert positions == sorted(set(positions))
        assert max(b - a for a, b in itertools.pairwise(positions)) <= 250
        assert positions[0] == 0 and 0 <= duration - positions[-1] <= 250
        start, finish = timestamp(samples[0][0]), timestamp(end)
        assert timestamp(play) < start < timestamp(samples[-1][0]) < finish
        assert duration <= (finish - start).total_seconds() * 1000 < duration + 250
        windows.append((start, finish))
    assert sender.rstrip().endswith(
        f"PASS runs={count} text={count // 2} voice={count // 2} events=0"
    )
    check_audio(proof, sender, windows)


def check_audio(proof, sender, windows):
    lines = (proof / "audio.log").read_text(encoding="utf-8").splitlines()
    (app,) = re.findall(r"target=\d+ renderer=\d+ pid=(\d+)", sender)
    assert f"ready app={app} exe='Grok Bot.exe' default=render/multimedia" in lines[0]
    (child,) = re.findall(
        rf"child pid=(\d+) parent={app} exe='Grok Bot.exe'", "\n".join(lines)
    )
    assert timestamp(lines[0]) < timestamp(sender.splitlines()[2])
    assert timestamp(lines[-1]) > windows[-1][1] + timedelta(seconds=1)
    assert "stopped samples=" in lines[-1]
    summary = dict(pair.split("=") for pair in lines[-1].split()[2:])
    assert float(summary["max_gap_ms"]) < 100
    active = []
    signal = []
    numbers = []
    for line in lines:
        if " sample " not in line:
            continue
        fields = dict(pair.split("=") for pair in line.split()[2:])
        numbers.append(int(fields["n"]))
        peak = float(fields["session"])
        if peak == 0:
            continue
        assert fields["pid"] == child
        assert fields["mute"] == fields["master_mute"] == "0"
        assert float(fields["volume"]) > 0 and float(fields["master"]) > 0
        assert float(fields["endpoint"]) > 0
        active.append(timestamp(line))
        if peak >= 0.01:
            signal.append(timestamp(line))
    assert numbers == sorted(set(numbers))
    assert numbers[0] == 1 and numbers[-1] == int(summary["samples"])
    assert len(active) == int(summary["active"])
    for start, finish in windows:
        boundary = finish + timedelta(milliseconds=200)
        burst = [t for t in active if start <= t <= boundary]
        assert burst and burst[0] < start + timedelta(milliseconds=200)
        assert burst[-1] > finish - timedelta(milliseconds=200)
        assert sum(start <= t <= finish for t in signal) >= len(burst) / 2
        assert max(b - a for a, b in itertools.pairwise(burst)) < timedelta(
            milliseconds=100
        )
        active = [t for t in active if not start <= t <= boundary]
    assert not active
