import logging
import sys
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest
import win32con as c

from jarvis import tray, voice
from jarvis.voice import Phase, Update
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


def test_only_ignored_speech_logs_the_transcript(caplog):
    caplog.set_level(logging.INFO)
    voice.route("Blue sky, please.", True, None, None)
    voice.route("Grok Bot, canceled request, never mind.", True, None, None)
    voice.route("Renfield, refused request.", True, None, None)
    assert "Blue sky, please." in caplog.text
    assert "canceled request" not in caplog.text
    assert "refused request" not in caplog.text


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
def api(desktop):
    def connect(guard):
        guard.window = (100, 101, 42)
        return SimpleNamespace(CurrentNativeWindowHandle=100, CurrentProcessId=42)

    send = Mock()
    send.connect.side_effect = connect
    send.wait_for.side_effect = lambda guard, read, description, **options: read()
    return SimpleNamespace(
        send=send,
        TextReply=Text,
        reply=Mock(),
        stable_text=Mock(return_value=Text()),
        play=Mock(),
        PAUSE="Pause voice memo",
    )


def test_actual_reply_selects_output_and_new_memo_plays_once(api, desktop, caplog):
    _, user, *_ = desktop
    user.GetForegroundWindow.return_value = 200
    caplog.set_level(logging.INFO)
    updates = []
    chat = voice.Chat(api, tray.Events())
    api.reply.return_value = Text()
    voice.route("Grok Bot, reply with a voice memo.", True, chat, updates.append)
    assert updates == [
        Update(Phase.SENDING, "Sending to Grok Bot"),
        Update(Phase.WAITING, "Waiting for a reply"),
        Update(Phase.OTHER, "Reply from Grok Bot", "blue sky"),
    ]
    api.stable_text.assert_called_once()
    api.play.assert_not_called()
    api.reply.return_value = SimpleNamespace(GetRuntimeId=lambda: (3, 5))
    voice.route("Grok Bot, reply in text.", True, chat, updates.append)
    with pytest.raises(RuntimeError):
        voice.route("Grok Bot, another.", True, chat, updates.append)
    api.play.assert_called_once()
    user.SetForegroundWindow.assert_not_called()
    assert (
        caplog.messages.count(
            "exchange end bot=Grok Bot foreground=0 focus=0 grok_focus=0 raw_focus=0"
        )
        == 3
    )
    assert updates.count(Update(Phase.PLAYING, "Playing voice memo")) == 1
    assert [u.reply for u in updates if u.reply is not None] == ["blue sky"]


def test_failed_send_never_retries_or_falls_back(api):
    updates = []
    chat = voice.Chat(api, tray.Events())
    api.send.send.side_effect = [RuntimeError(), None]
    with pytest.raises(RuntimeError):
        voice.route("Renfield old, hi.", False, chat, updates.append)
    assert updates == [Update(Phase.SENDING, "Sending to Renfield (old)")]
    api.reply.return_value = Text()
    voice.route("Grok Bot, hi.", False, chat, updates.append)
    assert [(c.args[2], c.kwargs["bot"]) for c in api.send.send.call_args_list] == [
        ("hi.", "Renfield (old)"),
        ("hi.", "Grok Bot"),
    ]
    assert updates[-1] == Update(Phase.OTHER, "Reply from Grok Bot", "blue sky")


def test_lost_playback_confirmation_never_replays(api, monkeypatch):
    monkeypatch.setattr(voice, "time", Mock(monotonic=lambda: 1))
    chat = voice.Chat(api, tray.Events())
    api.reply.return_value = SimpleNamespace(GetRuntimeId=lambda: (9,))
    api.play.side_effect = RuntimeError()
    api.send.controls.side_effect = [[SimpleNamespace(CurrentName=api.PAUSE)], []]
    for _ in range(2):
        with pytest.raises(RuntimeError):
            voice.route("Grok Bot, hi.", True, chat, Mock())
    api.play.assert_called_once()


def test_voice_status_tracks_transcription_send_playback_and_failure(
    api, desktop, monkeypatch, caplog
):
    class StopListening(BaseException):
        pass

    gui, user, thread, dll, _ = desktop
    caplog.set_level(logging.INFO)
    timeline = []
    turns = iter([True, True, False])

    @contextmanager
    def stream(**kwargs):
        speaking = next(turns)
        samples = iter([1] + [0] * 94)

        def read(size):
            if not speaking:
                raise StopListening
            return np.full((size, 1), next(samples), np.float32), False

        timeline.append("opened")
        yield SimpleNamespace(read=read)
        timeline.append("closed")

    def transcribe(audio):
        timeline.append("transcribe")
        foreground = user.SetWinEventHook.call_args_list[0].args[3]
        foreground(10, c.EVENT_SYSTEM_FOREGROUND, 200, 0, 0, 4, 123)
        focus(200)
        return "Grok Bot, private request.", 0

    decide = voice.decide

    def choose_bot(transcript):
        focus(201)
        return decide(transcript)

    monkeypatch.setattr(voice, "decide", choose_bot)
    worker = Mock(transcribe=transcribe)
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(InputStream=stream))
    monkeypatch.setitem(sys.modules, "probes.grok", SimpleNamespace(replies=api))
    monkeypatch.setattr("probes.speech.audio.VoiceDetector", lambda: np.any)
    monkeypatch.setattr("probes.speech.recognizer.Recognizer", lambda: worker)
    monkeypatch.setattr(
        voice, "time", Mock(sleep=lambda _: pytest.fail("Unexpected retry"))
    )

    def send(*args, **kwargs):
        timeline.append("send")
        if api.send.send.call_count == 2:
            raise RuntimeError("Draft present")
        focus(100)

    def focus(hwnd):
        hook = user.SetWinEventHook.call_args.args[3]
        hook(11, c.EVENT_OBJECT_FOCUS, hwnd, -4, 1, 4, 124)

    def play(*args, **kwargs):
        timeline.append("play")
        focus(101)

    def reply(*args, **kwargs):
        timeline.append("read")
        return SimpleNamespace(GetRuntimeId=lambda: (3,))

    api.send.send.side_effect = send
    api.reply.side_effect = reply
    api.play.side_effect = play
    dll.FrostUpdate.side_effect = lambda *args: timeline.append(args)

    def pump():
        gui.PostMessage.side_effect = gui.WNDCLASS.return_value.lpfnWndProc
        with pytest.raises(StopListening):
            voice.run(*thread.call_args.kwargs["args"])

    gui.PumpMessages.side_effect = pump
    tray.run(True)
    assert "private request" not in caplog.text
    counts = "foreground=0 focus=0 grok_focus=2 raw_focus=2"
    assert f"exchange end bot=Grok Bot {counts}" in caplog.messages
    assert f"voice turn ended {counts}" in caplog.messages
    assert (
        "voice turn ended foreground=0 focus=0 grok_focus=0 raw_focus=0"
        in caplog.messages
    )
    assert caplog.text.count("classification=allowed_grok_focus") == 2
    assert "outside menu foreground=2 focus=6" in caplog.messages
    assert "totals foreground=2 focus=6" in caplog.messages
    user.SetForegroundWindow.assert_not_called()
    assert timeline == [
        (5, "Starting", None),
        "opened",
        (0, "Listening", None),
        "closed",
        (1, "Heard you", None),
        "transcribe",
        (2, "Sending to Grok Bot", None),
        "send",
        (3, "Waiting for a reply", None),
        "read",
        (4, "Playing voice memo", None),
        "play",
        "opened",
        (0, "Listening again", None),
        "closed",
        (1, "Heard you", None),
        "transcribe",
        (2, "Sending to Grok Bot", None),
        "send",
        "opened",
        (0, "Listening again · Exchange failed, see log", None),
    ]


@pytest.fixture
def desktop(monkeypatch):
    gui = Mock(
        NIM_ADD=0, NIM_MODIFY=1, NIM_DELETE=2, NIF_ICON=1, NIF_TIP=2, NIF_MESSAGE=4
    )
    gui.CreateWindowEx.return_value = 100
    gui.CreatePopupMenu.return_value = 200
    gui.GetCursorPos.return_value = (1, 2)
    user = Mock()
    user.GetForegroundWindow.return_value = 100
    user.GetWindowThreadProcessId.side_effect = lambda hwnd, pid: setattr(
        pid._obj, "value", 42
    )
    user.SetWinEventHook.side_effect = [10, 11]
    thread = Mock()
    monkeypatch.setattr(tray, "Thread", thread)
    monkeypatch.setattr(tray, "gui", gui)
    monkeypatch.setattr(tray, "user", user)
    monkeypatch.setattr(tray, "win32api", Mock())
    display = Mock(return_value=((-1920, 20, 0, 1040), 144))
    monkeypatch.setattr(tray, "display", display)
    dll = Mock()
    monkeypatch.setattr(tray.ct, "OleDLL", lambda path: dll)
    return gui, user, thread, dll, display


@pytest.mark.parametrize(
    "entry,current,hwnd,pid",
    [
        (200, 200, 101, 42),
        (200, 100, 101, 42),
        (100, 200, 101, 42),
        (100, 100, 102, 42),
        (100, 100, 101, 43),
        (100, 100, 101, 0),
    ],
)
def test_unexpected_focus_is_never_discounted(
    desktop, caplog, entry, current, hwnd, pid
):
    _, user, *_ = desktop
    user.GetForegroundWindow.return_value = entry
    user.GetWindowThreadProcessId.side_effect = lambda hwnd, out: setattr(
        out._obj, "value", pid
    )
    events = tray.Events()
    caplog.set_level(logging.INFO)
    with events.exchange("Grok Bot"):
        events.connected((100, 101, 42))
        user.GetForegroundWindow.return_value = current
        events.record(11, c.EVENT_OBJECT_FOCUS, hwnd, -4, 1, 4, 124)
    assert "classification=unexpected_focus" in caplog.text
    assert (
        "exchange end bot=Grok Bot foreground=0 focus=1 grok_focus=0 raw_focus=1"
        in caplog.messages
    )


def test_foreground_round_trip_and_exchange_boundaries(desktop, caplog):
    events = tray.Events()
    caplog.set_level(logging.INFO)
    start = events.counts

    def focus():
        events.record(11, c.EVENT_OBJECT_FOCUS, 101, -4, 1, 4, 124)

    with events.exchange("Grok Bot"):
        focus()
        events.record(10, c.EVENT_SYSTEM_FOREGROUND, 200, 0, 0, 4, 125)
        events.record(10, c.EVENT_SYSTEM_FOREGROUND, 100, 0, 0, 4, 126)
        events.connected((100, 101, 42))
        focus()
    assert (
        "exchange end bot=Grok Bot foreground=2 focus=2 grok_focus=0 raw_focus=2"
        in caplog.messages
    )
    with events.exchange("Grok Bot"):
        focus()
        events.connected((100, 101, 42))
        focus()
    focus()
    assert (
        "exchange end bot=Grok Bot foreground=0 focus=1 grok_focus=1 raw_focus=2"
        in caplog.messages
    )
    events.report("voice turn ended", start)
    assert (
        "voice turn ended foreground=2 focus=4 grok_focus=1 raw_focus=5"
        in caplog.messages
    )


def test_menu_foreground_disqualifies_later_grok_focus(desktop, caplog):
    events = tray.Events()
    caplog.set_level(logging.INFO)
    with events.observe(), events.exchange("Grok Bot"):
        events.connected((100, 101, 42))
        events.menu = True
        events.record(10, c.EVENT_SYSTEM_FOREGROUND, 200, 0, 0, 4, 125)
        events.record(11, c.EVENT_OBJECT_FOCUS, 101, -4, 1, 4, 126)
        events.menu = False
        events.record(11, c.EVENT_OBJECT_FOCUS, 101, -4, 1, 4, 127)
    assert "classification=menu_focus" in caplog.text
    assert "classification=unexpected_focus" in caplog.text
    assert "totals foreground=1 focus=2" in caplog.messages
    assert "outside menu foreground=0 focus=1" in caplog.messages
    assert (
        "exchange end bot=Grok Bot foreground=0 focus=1 grok_focus=0 raw_focus=1"
        in caplog.messages
    )


def test_frost_delivers_full_replies_and_repositions_in_place(desktop, caplog):
    gui, user, thread, dll, display = desktop
    caplog.set_level(logging.INFO)
    body = "Olá & café — 😀\r\n\r\n" * 1000

    def pump():
        post = thread.call_args.kwargs["args"][2]
        dispatch = gui.WNDCLASS.return_value.lpfnWndProc
        post(Update(Phase.LISTENING, "Listening"))
        post(Update(Phase.OTHER, "Reply from Grok Bot", body))
        post(Update(Phase.LISTENING, "Listening again"))
        dll.FrostUpdate.assert_called_once_with(5, "Starting", None)
        for _ in range(3):
            dispatch(100, tray.UPDATE, 0, 0)
        display.return_value = ((0, 0, 2560, 1380), 120)
        dispatch(100, c.WM_DISPLAYCHANGE, 0, 0)
        display.return_value = ((0, 0, 2560, 1300), 120)
        dispatch(100, c.WM_SETTINGCHANGE, c.SPI_SETWORKAREA, 0)
        post(Update(Phase.OTHER, "Reply from Grok Bot", "replacement"))
        dispatch(100, tray.UPDATE, 0, 0)
        dll.FrostClose.assert_not_called()
        user.SetForegroundWindow.assert_not_called()

    gui.PumpMessages.side_effect = pump
    tray.run(True)
    dll.FrostOpen.assert_called_once()
    dll.FrostClose.assert_called_once_with()

    def placement(args):
        rect = args.args[0]._obj
        return rect.left, rect.top, rect.right, rect.bottom, args.args[1]

    assert placement(dll.FrostOpen.call_args) == (-1920, 20, 0, 1040, 144)
    assert [placement(args) for args in dll.FrostPlace.call_args_list] == [
        (0, 0, 2560, 1380, 120),
        (0, 0, 2560, 1300, 120),
    ]
    assert dll.FrostUpdate.call_args_list == [
        call(5, "Starting", None),
        call(0, "Listening", None),
        call(5, "Reply from Grok Bot", body),
        call(0, "Listening again", None),
        call(5, "Reply from Grok Bot", "replacement"),
    ]
    assert "status=Listening again" in caplog.text
    assert "replacement" not in caplog.text and "Olá" not in caplog.text


def test_frost_update_failure_is_visible_and_quit_still_works(desktop, caplog):
    gui, _, thread, dll, _ = desktop
    dll.FrostUpdate.side_effect = [None, OSError("Frost failure")]

    def pump():
        post = thread.call_args.kwargs["args"][2]
        dispatch = gui.WNDCLASS.return_value.lpfnWndProc
        post(Update(Phase.HEARD, "Heard you"))
        dispatch(100, tray.UPDATE, 0, 0)
        assert "Overlay failed" in gui.Shell_NotifyIcon.call_args.args[1][-1]
        dispatch(100, c.WM_CLOSE, 0, 0)
        gui.PostQuitMessage.assert_called_once_with(0)

    gui.PumpMessages.side_effect = pump
    tray.run(True)
    assert "Frost failure" in caplog.text
    dll.FrostClose.assert_called_once_with()


def test_frost_startup_failure_keeps_tray_but_never_starts_voice(desktop, caplog):
    gui, _, thread, dll, _ = desktop
    dll.FrostOpen.side_effect = OSError("Frost unavailable")
    tray.run(True)
    thread.assert_not_called()
    gui.PumpMessages.assert_called_once_with()
    assert "Overlay failed" in gui.Shell_NotifyIcon.call_args_list[1].args[1][-1]
    assert "Frost unavailable" in caplog.text
    dll.FrostClose.assert_not_called()


def test_tray_quit_and_global_events(desktop, caplog):
    gui, user, thread, dll, _ = desktop
    caplog.set_level(logging.INFO)

    def pump():
        fg, focus = user.SetWinEventHook.call_args_list
        assert fg.args[:3] == (3, 3, None)
        assert focus.args[:3] == (32773, 32773, None)
        assert fg.args[4:] == focus.args[4:] == (0, 0, 0)
        _, events, post = thread.call_args.kwargs["args"]
        dispatch = gui.WNDCLASS.return_value.lpfnWndProc
        post(Update(Phase.LISTENING, "Listening"))
        dispatch(100, tray.UPDATE, 0, 0)
        assert "Grok Bot only" in gui.Shell_NotifyIcon.call_args.args[1][-1]
        assert "Listening" in gui.Shell_NotifyIcon.call_args.args[1][-1]
        fg.args[3](10, 3, 100, 0, 0, 4, 123)
        with events.exchange("Grok Bot"):
            focus.args[3](11, 32773, 100, -4, 1, 4, 124)
            fg.args[3](10, 3, 100, 0, 0, 4, 125)
            post(Update(Phase.OTHER, "Reply from Grok Bot", "blue sky"))
        dispatch(100, tray.UPDATE, 0, 0)
        dll.FrostUpdate.assert_called_with(5, "Reply from Grok Bot", "blue sky")
        focus.args[3](11, 32773, 100, -4, 1, 4, 126)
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
    assert "overlay closed foreground=2 focus=2" in caplog.text
    assert "exchange end bot=Grok Bot foreground=1 focus=1" in caplog.text
    assert "EVENT_OBJECT_FOCUS tick=124" in caplog.text
    assert user.UnhookWinEvent.call_count == 2
    assert gui.Shell_NotifyIcon.call_args_list[-1] == call(2, (100, 1))
    assert (
        gui.CreateWindowEx.call_args.args[0] == c.WS_EX_TOOLWINDOW | c.WS_EX_NOACTIVATE
    )
    assert gui.CreateWindowEx.call_args.args[3] == c.WS_POPUP
    thread.return_value.join.assert_not_called()
