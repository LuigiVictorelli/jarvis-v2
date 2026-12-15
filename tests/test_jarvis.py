import logging
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest
import win32con as c

from jarvis import tray, voice
from probes.grok.overlay import render
from probes.speech.audio import BLOCK


@pytest.mark.parametrize(
    "phrase",
    [
        "Grok Bot, never mind.",
        "Grok Bot",
        "Ignore this.",
        "Samwise, hi",
        "Renfield old, hi",
        "Renfield, hi",
        "Claudia, hi",
        "Jarvis, hi",
    ],
)
def test_safe_mode_refuses_before_chat_access(phrase):
    voice.route(phrase, True, None, None)


def test_audio_overrun_discards_partial_turn_through_silence():
    samples = iter([1, 2, 3] + [0] * 94 + [4] + [0] * 94)

    def read(size):
        value = next(samples)
        return np.full((size, 1), value, np.float32), value == 2

    @contextmanager
    def stream(**kwargs):
        yield SimpleNamespace(read=read)

    result = voice.listen(stream, np.any, Mock())
    assert result.sum() == 4 * BLOCK


class Text:
    body = "blue sky"


@pytest.fixture
def api():
    send = Mock()
    send.wait_for.side_effect = lambda guard, read, description, **options: read()
    return SimpleNamespace(
        send=send,
        TextReply=Text,
        reply=Mock(),
        stable_text=Mock(return_value=Text()),
        play=Mock(),
        PAUSE="Pause voice memo",
    )


def test_actual_reply_selects_output_and_new_memo_plays_once(api):
    show = Mock()
    chat = voice.Chat(api, tray.Events())
    api.reply.return_value = Text()
    voice.route("Grok Bot, reply with a voice memo.", True, chat, show)
    show.assert_called_once_with(voice.Reply("Grok Bot", "blue sky"))
    api.stable_text.assert_called_once()
    api.play.assert_not_called()
    api.reply.return_value = SimpleNamespace(GetRuntimeId=lambda: (3, 5))
    voice.route("Grok Bot, reply in text.", True, chat, show)
    with pytest.raises(RuntimeError):
        voice.route("Grok Bot, another.", True, chat, show)
    api.play.assert_called_once()
    show.assert_called_once()


def test_failed_send_never_retries_or_falls_back(api):
    show = Mock()
    chat = voice.Chat(api, tray.Events())
    api.send.send.side_effect = [RuntimeError(), None]
    with pytest.raises(RuntimeError):
        voice.route("Renfield old, hi.", False, chat, show)
    api.reply.return_value = Text()
    voice.route("Grok Bot, hi.", False, chat, show)
    assert [(c.args[2], c.kwargs["bot"]) for c in api.send.send.call_args_list] == [
        ("hi.", "Renfield (old)"),
        ("hi.", "Grok Bot"),
    ]
    show.assert_called_once_with(voice.Reply("Grok Bot", "blue sky"))


def test_lost_playback_confirmation_never_replays(api, monkeypatch):
    monkeypatch.setattr(voice, "time", Mock(monotonic=lambda: 1))
    chat = voice.Chat(api, tray.Events())
    api.reply.return_value = SimpleNamespace(GetRuntimeId=lambda: (9,))
    api.play.side_effect = RuntimeError()
    api.send.controls.side_effect = [[SimpleNamespace(CurrentName=api.PAUSE)], []]
    for _ in range(2):
        with pytest.raises(RuntimeError):
            voice.route("Grok Bot, hi.", True, chat, None)
    api.play.assert_called_once()


def test_replacement_has_a_fresh_deadline(monkeypatch):
    visible = []

    @contextmanager
    def overlay(body, work, dpi, *, bot, bottom_right):
        assert not visible and bottom_right
        visible.append(body)
        yield
        visible.remove(body)

    monkeypatch.setattr(tray, "overlay", overlay)
    monkeypatch.setattr(tray, "display", lambda: (None, 96))
    clock = Mock()
    monkeypatch.setattr(tray, "time", clock)
    card = tray.Card()
    clock.monotonic.return_value = 10
    card.show("Grok Bot", "first")
    clock.monotonic.return_value = 19
    card.show("Grok Bot", "second")
    clock.monotonic.return_value = 20
    card.expire()
    assert visible == ["second"]
    clock.monotonic.return_value = 29
    card.expire()
    assert not visible


@pytest.mark.parametrize("dpi", [96, 144, 192])
def test_card_above_taskbar_on_negative_monitor(dpi):
    with render("blue sky", (-1920, 20, 0, 1040), dpi, bottom_right=True) as (
        _,
        (x, y),
        (width, height),
    ):
        assert -x - width == 1040 - y - height == dpi // 4


def test_long_reply_shows_a_marked_preview_above_taskbar(monkeypatch):
    work = (0, 0, 1280, 720)
    shown = []

    @contextmanager
    def draw(body, work, dpi, **kwargs):
        with render(body, work, dpi, **kwargs) as (_, (x, y), (width, height)):
            assert x + width == 1256 and y > 0 and y + height == 696
            shown.append(body)
            yield

    monkeypatch.setattr(tray, "display", lambda: (work, 96))
    monkeypatch.setattr(tray, "overlay", draw)
    card = tray.Card()
    card.show("Grok Bot", "Blue sky\n" * 100)
    card.close()
    assert len(shown) == 1
    assert shown[0].startswith("Blue sky") and shown[0].endswith("…")


def test_tray_quit_and_global_events(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    gui = Mock(
        NIM_ADD=0, NIM_MODIFY=1, NIM_DELETE=2, NIF_ICON=1, NIF_TIP=2, NIF_MESSAGE=4
    )
    gui.CreateWindowEx.return_value = 100
    gui.CreatePopupMenu.return_value = 200
    gui.GetCursorPos.return_value = (1, 2)
    user = Mock()
    user.SetWinEventHook.side_effect = [10, 11]
    thread = Mock()
    monkeypatch.setattr(tray, "Thread", thread)
    monkeypatch.setattr(tray, "gui", gui)
    monkeypatch.setattr(tray, "user", user)
    monkeypatch.setattr(tray, "win32api", Mock())
    monkeypatch.setattr(tray, "display", lambda: ((0, 0, 2560, 1380), 120))
    clock = Mock()
    monkeypatch.setattr(tray, "time", clock)
    visible = []

    @contextmanager
    def show(body, *args, **kwargs):
        visible.append(body)
        try:
            yield
        finally:
            visible.remove(body)

    monkeypatch.setattr(tray, "overlay", show)

    def pump():
        fg, focus = user.SetWinEventHook.call_args_list
        assert fg.args[:3] == (3, 3, None)
        assert focus.args[:3] == (32773, 32773, None)
        assert fg.args[4:] == focus.args[4:] == (0, 0, 0)
        _, events, post = thread.call_args.kwargs["args"]
        dispatch = gui.WNDCLASS.return_value.lpfnWndProc
        post("listening")
        dispatch(100, tray.UPDATE, 0, 0)
        assert "Grok Bot only" in gui.Shell_NotifyIcon.call_args.args[1][-1]
        assert "listening" in gui.Shell_NotifyIcon.call_args.args[1][-1]
        fg.args[3](10, 3, 100, 0, 0, 4, 123)
        with events.exchange("Grok Bot"):
            focus.args[3](11, 32773, 100, -4, 1, 4, 124)
            fg.args[3](10, 3, 100, 0, 0, 4, 125)
            post(voice.Reply("Grok Bot", "blue sky"))
        clock.monotonic.return_value = 10
        dispatch(100, tray.UPDATE, 0, 0)
        assert visible == ["blue sky"]
        focus.args[3](11, 32773, 100, -4, 1, 4, 126)
        clock.monotonic.return_value = 20
        dispatch(100, c.WM_TIMER, 1, 0)
        assert not visible
        user.SetForegroundWindow.assert_not_called()

        choices = iter([0, 1])

        def menu(*args):
            assert user.SetForegroundWindow.call_args.args[0].value == 100
            fg.args[3](10, 3, 100, 0, 0, 4, 127)
            focus.args[3](11, 32773, 100, -4, 1, 4, 128)
            return next(choices)

        user.TrackPopupMenu.side_effect = menu
        dispatch(100, tray.TRAY, 1, c.WM_RBUTTONUP)
        gui.PostQuitMessage.assert_not_called()
        gui.PostMessage.assert_called_with(100, c.WM_NULL, 0, 0)
        dispatch(100, tray.TRAY, 1, c.WM_RBUTTONUP)
        gui.PostQuitMessage.assert_called_once_with(0)
        assert gui.PostMessage.call_args_list.count(call(100, c.WM_NULL, 0, 0)) == 2

    gui.PumpMessages.side_effect = pump
    tray.run(True)
    assert "totals foreground=4 focus=4" in caplog.text
    assert "outside menu foreground=2 focus=2" in caplog.text
    assert "card closed foreground=0 focus=1" in caplog.text
    assert "exchange end bot=Grok Bot foreground=1 focus=1" in caplog.text
    assert "EVENT_OBJECT_FOCUS tick=124" in caplog.text
    assert user.UnhookWinEvent.call_count == 2
    assert gui.Shell_NotifyIcon.call_args_list[-1] == call(2, (100, 1))
    assert (
        gui.CreateWindowEx.call_args.args[0] == c.WS_EX_TOOLWINDOW | c.WS_EX_NOACTIVATE
    )
    assert gui.CreateWindowEx.call_args.args[3] == c.WS_POPUP
    thread.return_value.join.assert_not_called()
