import re
from datetime import datetime
from pathlib import Path

PROOF = Path(__file__).parents[1] / "probes" / "grok" / "switch"


def test_switch_deliveries():
    log = (PROOF / "runs.log").read_text(encoding="utf-8-sig")
    starts = ["samwise", "Claudia", "Renfield", "Renfield (old)", "Jarvis"]
    runs = re.split(r"(?m)^(?=\S+ run=)", log)[1:]
    assert len(runs) == 20
    prompts = set()
    for number, run in enumerate(runs, 1):
        start = starts[(number - 1) % len(starts)]
        assert f"run={number}/20 " in run
        assert "events=0 restored=true renderer_visible=true" in run
        assert f"start={start!r} current=page heading={start!r}" in run
        assert "selected_before=False" in run
        (prompt,) = re.findall(r"SetValue '(jarvis test [0-9a-f]+, reply ok)'", run)
        assert prompt not in prompts
        prompts.add(prompt)
        assert (
            f"heading='Grok Bot' current=page draft=empty prior_match=false SetValue '{prompt}'"
            in run
        )
        assert run.count("readback=exact DoDefaultAction 'Send message'") == 1
        assert (
            f"heading='Grok Bot' visible sand-message='You {prompt}' draft=empty" in run
        )
        assert (
            f"reply_after='{prompt}' heading='Grok Bot' current=page idle=true" in run
        )
    assert log.rstrip().endswith("PASS runs=20 events=0")


def test_continuous_foreground_coverage():
    sender = (PROOF / "runs.log").read_text(encoding="utf-8-sig").splitlines()
    witness = (PROOF / "witness.log").read_text(encoding="utf-8-sig").splitlines()
    (hwnd,) = set(re.findall(r"hwnd=(\d+)", "\n".join(sender + witness)))
    assert hwnd != "0"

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
