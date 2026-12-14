from contextlib import closing
from types import SimpleNamespace

import numpy as np
import pytest

from probes.speech.__main__ import compare, microphone, trial
from probes.speech.audio import BLOCK, RATE, WAIT, Listener, load, save
from probes.speech.recognizer import Recognizer
from probes.speech.turn import Decision


def test_silence_resets_on_speech_and_emits_once():
    listener = Listener(lambda block: block.any())
    silent = np.zeros(BLOCK, np.float32)
    speech = np.ones(BLOCK, np.float32)
    for _ in range(100):
        assert listener.push(silent) is None
    for _ in range(2):
        assert listener.push(speech) is None
        for _ in range(WAIT // BLOCK):
            assert listener.push(silent) is None
    utterance = listener.push(silent)
    assert utterance is not None
    assert WAIT <= utterance.ready - utterance.end < WAIT + BLOCK
    assert utterance.audio.sum() == 2 * BLOCK
    for _ in range(100):
        assert listener.push(silent) is None


def test_recording_round_trip(tmp_path):
    samples = np.linspace(-1, 1, RATE, dtype=np.float32)
    path = tmp_path / "recording.wav"
    save(path, samples)
    np.testing.assert_allclose(load(path), samples, atol=1 / 32768)


def echo(pipe):
    pipe.send(("cuda", "int8_float32"))
    while (audio := pipe.recv()) is not None:
        pipe.send((str(len(audio)), 1.0))


def test_worker_death_replays_pending_audio():
    with closing(Recognizer(target=echo)) as worker:
        worker.worker.kill()
        worker.worker.join(5)
        assert worker.transcribe(np.ones(BLOCK)) == ("512", 1.0)
        assert worker.restarts == 1
    assert not worker.worker.is_alive()


def fail(pipe):
    pipe.send(("cuda", "int8_float32"))
    pipe.recv()


def test_repeated_crash_fails_instead_of_ignoring_speech():
    with closing(Recognizer(target=fail)) as worker:
        with pytest.raises((EOFError, OSError)):
            worker.transcribe(np.ones(BLOCK))
        assert worker.restarts == 1
        assert not worker.worker.is_alive()


def test_missed_utterance_fails_even_when_ignore_is_expected():
    score = compare({"kind": "ignore"}, None)
    assert score["actual"] is None
    assert not score["words_match"]
    assert not score["pass"]


def test_mic_buffers_are_copied_and_only_a_completed_turn_routes(monkeypatch):
    class Stream:
        def __init__(self, *, callback, **settings):
            self.callback = callback

        def __enter__(self):
            clock = SimpleNamespace(currentTime=0, inputBufferAdcTime=0)
            buffer = np.ones((BLOCK, 1), np.float32)
            self.callback(buffer, BLOCK, clock, "")
            buffer.fill(0)
            for _ in range(94):
                self.callback(buffer, BLOCK, clock, "")

        def __exit__(self, *args):
            pass

    monkeypatch.setattr("sounddevice.InputStream", Stream)
    times = iter([i * BLOCK / RATE for i in range(95)] + [3.408])
    monkeypatch.setattr("probes.speech.__main__.perf_counter", lambda: next(times))
    captured = []
    worker = SimpleNamespace(transcribe=lambda audio: ("Jarvis, Hi!", 1))
    with closing(microphone(captured)) as blocks:
        row, decision = trial(blocks, Listener(np.any), worker)
    assert len(captured) == 95
    assert row["quiet_ms"] == 3008
    assert row["latency_ms"] == 408
    assert decision == Decision("route", "Jarvis", "Hi!")
    assert not compare({"bot": "Jarvis", "prompt": "hi!"}, decision)["pass"]
