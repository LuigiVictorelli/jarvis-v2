import logging
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def memo(monkeypatch):
    button = SimpleNamespace(CurrentName="Play voice memo")
    speed = SimpleNamespace(CurrentName="Playback speed 1x")
    group = SimpleNamespace(buttons=[button, speed])
    slider = Mock(CurrentName="Voice memo position")
    value = slider.GetCurrentPattern.return_value.QueryInterface.return_value
    action = Mock()
    guard = Mock()
    samples = []

    def wait_for(recorder, condition, description, **kwargs):
        while samples:
            recorder.check()
            sample = samples.pop(0)
            if sample is None:
                button.CurrentName = "Play voice memo"
                group.sliders = []
            else:
                button.CurrentName = "Pause voice memo"
                value.CurrentValue, value.CurrentMaximum = sample
                group.sliders = [slider]
            if result := condition():
                return result
        raise TimeoutError(description)

    send = Mock(
        BOT="Grok Bot",
        controls=getattr,
        wait_for=wait_for,
        uia=Mock(UIA_ButtonControlTypeId="buttons", UIA_SliderControlTypeId="sliders"),
    )
    send.MSAAControl.return_value = action
    send.client.CompareElements.return_value = True
    monkeypatch.setitem(sys.modules, "send", send)
    probe = Path(__file__).parents[1] / "probes" / "grok" / "replies.py"
    play = runpy.run_path(str(probe))["play"]
    play.__globals__["reply"] = Mock(return_value=group)

    def replay(*trace):
        samples.extend(trace)
        play(None, guard, group, "private prompt")
        assert not samples

    return SimpleNamespace(
        replay=replay,
        action=action.DoDefaultAction,
        speed=speed,
        send=send,
        guard=guard,
    )


@pytest.mark.parametrize(
    "loading",
    [[(0, 1008)], [(0, 1000), (0, 1008)], [(0, 1000)]],
    ids=["stable", "corrected-at-zero", "corrected-on-first-advance"],
)
def test_memo_uses_loaded_duration_and_waits_for_idle(memo, loading):
    positions = [34, 139, 245, 351, 452, 557, 662, 769, 873, 978]
    progress = [(position, 1008) for position in positions]
    memo.replay(*loading, *progress, None)
    memo.action.assert_called_once()
    memo.send.log.assert_called_with("player='Play voice memo' slider=absent")


@pytest.mark.parametrize(
    "trace",
    [
        [(251, 1008)],
        [(0, 1000), (251, 1008)],
        [(0, 1008), None],
        [(0, 1008), (34, 1008), (139, 1008), None],
        [(34, 1008), (139, 1008), (0, 1008)],
        [(34, 1008), (139, 1008), (138, 1008)],
        [(34, 1008), (139, 1009)],
        [(34, 1008), (0, 0)],
    ],
)
def test_memo_rejects_missed_start_interruption_or_change(memo, trace):
    with pytest.raises(RuntimeError):
        memo.replay(*trace)
    memo.action.assert_called_once()


def test_memo_requires_idle_even_near_end(memo):
    with pytest.raises(TimeoutError):
        memo.replay((0, 300), (100, 300), (200, 300), (300, 300))
    memo.action.assert_called_once()


def test_memo_logs_rejected_sample_without_content(memo, caplog):
    with caplog.at_level(logging.INFO), pytest.raises(RuntimeError):
        memo.replay((34, 1008), (139, 1009))
    assert "position_ms=34 duration_ms=1008" in caplog.text
    assert "position_ms=139 duration_ms=1009" in caplog.text
    assert "private prompt" not in caplog.text


@pytest.mark.parametrize("failure", ["speed", "identity", "guard"])
def test_memo_checks_before_play(memo, failure):
    if failure == "speed":
        memo.speed.CurrentName = "Playback speed 2x"
    elif failure == "identity":
        memo.send.client.CompareElements.return_value = False
    else:
        memo.guard.check.side_effect = RuntimeError()
    with pytest.raises(RuntimeError):
        memo.replay()
    memo.action.assert_not_called()
