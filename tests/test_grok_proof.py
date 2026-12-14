import re
from datetime import datetime
from pathlib import Path

import pytest

GROK = Path(__file__).parents[1] / "probes" / "grok"
SERIES = ["switch", "covered", "minimized"]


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
            assert "restored=true renderer_visible=true" in run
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


@pytest.mark.parametrize("series", SERIES)
def test_continuous_foreground_coverage(series):
    proof = GROK / series
    sender = (proof / "runs.log").read_text(encoding="utf-8-sig").splitlines()
    witness = (proof / "witness.log").read_text(encoding="utf-8-sig").splitlines()
    (hwnd,) = set(re.findall(r"hwnd=(\d+)", "\n".join(sender + witness)))
    assert hwnd != "0"
    (target,) = re.findall(r"target=(\d+)", sender[1])
    assert target != hwnd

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
