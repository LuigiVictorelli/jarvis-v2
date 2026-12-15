import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest


@pytest.fixture
def find_child(monkeypatch):
    find = Mock(side_effect=[2, 0])
    monkeypatch.setitem(sys.modules, "win32gui", SimpleNamespace(FindWindowEx=find))
    return find


@pytest.fixture
def send(monkeypatch, find_child):
    client = Mock()
    monkeypatch.setitem(sys.modules, "comtypes", SimpleNamespace(client=client))
    monkeypatch.setitem(sys.modules, "comtypes.client", client)
    path = Path(__file__).parents[1] / "probes" / "grok" / "send.py"
    return runpy.run_path(str(path))["send"].__globals__


@pytest.fixture
def grok(send):
    root = SimpleNamespace(
        CurrentClassName="Chrome_WidgetWin_1",
        CurrentNativeWindowHandle=1,
        CurrentProcessId=10,
    )
    send.update(
        user=SimpleNamespace(
            GetForegroundWindow=lambda: 99, IsWindowVisible=lambda hwnd: False
        ),
        process=lambda hwnd: "Grok Bot.exe",
        process_id=lambda hwnd: {1: 10, 2: 10, 4: 20}[hwnd],
        elements=lambda *args: [root],
        controls=Mock(return_value=[]),
        msaa_document=Mock(),
        time=SimpleNamespace(monotonic=Mock(side_effect=range(100)), sleep=Mock()),
    )
    send["msaa_document"].return_value.accLocation.return_value = (10, 20, 80, 60)
    send["client"].RawViewWalker.GetParentElement.side_effect = lambda doc: doc.parent
    return root, SimpleNamespace(parent=SimpleNamespace(CurrentNativeWindowHandle=2))


def test_connect_recovers_empty_document_read(send, grok, find_child, caplog):
    root, document = grok
    send["controls"].side_effect = [[], [], [document]]
    guard = send["Guard"]()
    with caplog.at_level("INFO"):
        assert send["connect"](guard) is root
    assert guard.window == (1, 2, 10)
    assert find_child.call_args_list == [
        call(1, 0, "Chrome_RenderWidgetHostHWND", None),
        call(1, 2, "Chrome_RenderWidgetHostHWND", None),
    ]
    send["msaa_document"].assert_called_once_with(2)
    guard.document.accHitTest.assert_called_with(50, 50)
    assert "documents=0" in caplog.text


def test_connect_uses_existing_document_without_native_lookup(send, grok, find_child):
    root, document = grok
    send["controls"].return_value = [document]
    guard = send["Guard"]()
    assert send["connect"](guard) is root
    assert guard.window == (1, 2, 10)
    find_child.assert_not_called()


@pytest.mark.parametrize("children", [[0], [2, 3], [4, 0]])
def test_reject_unsafe_renderer_before_msaa(send, grok, find_child, children):
    find_child.side_effect = children
    with pytest.raises(RuntimeError):
        send["connect"](send["Guard"]())
    send["msaa_document"].assert_not_called()


@pytest.mark.parametrize("initial", [True, False])
def test_connect_rejects_ambiguous_documents(send, grok, find_child, initial):
    _, document = grok
    pair = [document, document]
    send["controls"].side_effect = [pair] if initial else [[], pair]
    with pytest.raises(RuntimeError):
        send["connect"](send["Guard"]())
    if initial:
        find_child.assert_not_called()
    else:
        send["msaa_document"].assert_called_once_with(2)


def test_connect_rejects_different_document_parent(send, grok):
    _, document = grok
    document.parent.CurrentNativeWindowHandle = 3
    send["controls"].side_effect = [[], [document]]
    with pytest.raises(RuntimeError):
        send["connect"](send["Guard"]())


def test_connect_times_out_without_document(send, grok):
    with pytest.raises(RuntimeError, match="Timed out"):
        send["connect"](send["Guard"]())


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
