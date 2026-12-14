import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def send(monkeypatch):
    client = Mock()
    monkeypatch.setitem(sys.modules, "comtypes", SimpleNamespace(client=client))
    monkeypatch.setitem(sys.modules, "comtypes.client", client)
    path = Path(__file__).parents[1] / "probes" / "grok" / "send.py"
    return runpy.run_path(str(path))["send"].__globals__


def test_app_keeps_reading_on_user_switch_but_stops_on_renderer_change(send):
    send.update(
        user=Mock(GetForegroundWindow=Mock(side_effect=[10, 12])),
        process_id=lambda handle: {1: 10, 2: 10, 3: 20}[handle],
    )
    guard = send["Guard"]()
    guard.window = (1, 2, 10)
    assert send["user"].GetForegroundWindow() == 12
    guard.check()
    guard.window = (1, 3, 10)
    with pytest.raises(RuntimeError):
        guard.check()


def test_probe_still_aborts_on_transient_foreground_change(send):
    user = Mock(GetForegroundWindow=lambda: 10, PeekMessageW=lambda *args: 0)
    send.update(user=user, process=lambda hwnd: "test", log=Mock())
    recorder = send["Recorder"]()
    recorder.record(None, 3, 12, 0, 0, 0, 100)
    with pytest.raises(RuntimeError):
        recorder.check()


def test_repeated_prompt_requires_a_new_visible_user_message(send):
    def message(number):
        return SimpleNamespace(
            CurrentName="You hello",
            CurrentClassName="sand-message",
            CurrentIsOffscreen=False,
            GetRuntimeId=lambda: (42, number),
        )

    row = SimpleNamespace(
        CurrentName="You 12:01", CurrentClassName="sand-virtual-transcript__row"
    )
    groups = [row, message(7)]
    send.update(controls=lambda root, kind: groups)
    previous = send["prior_messages"](None, "hello")
    assert not send["sent"](None, "hello", previous=previous)
    groups.extend([row, message(8)])
    assert send["sent"](None, "hello", previous=previous)
    groups[-1].CurrentIsOffscreen = True
    assert not send["sent"](None, "hello", previous=previous)


@pytest.mark.parametrize("failure", ["draft", "switched", "submit"])
def test_send_stops_at_first_failed_guard_or_action(send, failure):
    entry = SimpleNamespace(CurrentName=send["MAIN"])
    setup, edit, submit = Mock(), Mock(), Mock()
    submit.DoDefaultAction.side_effect = RuntimeError()
    prompt = "blue sky"
    send.update(
        sidebar=lambda root: [entry],
        heading=lambda root: "Grok Bot",
        selected=Mock(side_effect=[True, True, failure != "switched"]),
        MSAAControl=Mock(side_effect=[setup, edit, submit]),
        wait_for=lambda guard, read, description: read(),
        composer=Mock(
            side_effect=[
                (edit, "draft" if failure == "draft" else ""),
                (edit, ""),
                (edit, prompt),
                (edit, prompt),
            ]
        ),
        prior_messages=lambda root, text: set(),
        controls=lambda root, kind: [SimpleNamespace(CurrentName="Send")],
    )
    with pytest.raises(RuntimeError):
        send["send"](None, Mock(), prompt)
    setup.DoDefaultAction.assert_called_once()
    if failure == "draft":
        edit.SetValue.assert_not_called()
    else:
        edit.SetValue.assert_called_once_with(prompt)
    assert submit.DoDefaultAction.call_count == int(failure == "submit")
