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


def test_transient_foreground_change_still_aborts(send, monkeypatch):
    monkeypatch.setitem(send, "user", Mock(GetForegroundWindow=lambda: 10))
    count = 0
    guard = send["Guard"](lambda: count)
    guard.check()
    count += 2
    with pytest.raises(RuntimeError):
        guard.check()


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
        sent=lambda root, text: False,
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
