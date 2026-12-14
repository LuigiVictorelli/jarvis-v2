import json
from dataclasses import asdict
from pathlib import Path

import pytest

from probes.speech.metrics import summary
from probes.speech.turn import decide

SPEECH = Path(__file__).parents[1] / "probes" / "speech"


def read_log(name):
    return [json.loads(line) for line in (SPEECH / name).read_text().splitlines()]


@pytest.mark.parametrize(
    ("name", "sources"),
    [
        ("live-first.jsonl", ["live-20261214-182421"]),
        ("headset-replay.jsonl", ["live-20261214-182421"]),
        ("live.jsonl", ["live-20261214-183310"]),
        ("live-replay.jsonl", ["live-20261214-183310"]),
        ("offline.jsonl", ["David", "Zira"]),
    ],
)
def test_speech_decisions_and_measurements(name, sources):
    config, idle, *rows, report = read_log(name)
    assert (config["model"], config["device"], config["compute"]) == (
        "medium.en",
        "cuda",
        "int8_float32",
    )
    assert (config["block"], config["rate"]) == (512, 16000)
    assert len(idle["idle"]) == 5
    assert report["restarts"] == 0
    assert report["summary"] == summary(rows)
    script = json.loads((SPEECH / "script.json").read_text())
    assert len(script) == 8
    assert report["summary"]["decisions"] == len(script) * len(sources)
    cases = (
        (source, index, entry)
        for source in sources
        for index, entry in enumerate(script, 1)
    )
    for (source, index, entry), row in zip(cases, rows, strict=True):
        assert row["source"] == source
        assert row["line"] == index
        assert row["say"] == entry["say"]
        assert row["quiet_ms"] == 3008
        assert row["latency_ms"] > 0
        expected = {
            "kind": entry.get("kind", "route"),
            "bot": entry.get("bot"),
            "prompt": entry.get("prompt"),
        }
        actual = asdict(decide(row["transcript"]))
        assert row["pass"]
        assert actual == row["actual"] == row["expected"] == expected


@pytest.mark.parametrize(
    ("recording", "result"),
    [
        ("live-first.jsonl", "headset-replay.jsonl"),
        ("live.jsonl", "live-replay.jsonl"),
    ],
)
def test_replay_reproduces_the_live_reading(recording, result):
    live = read_log(recording)
    replay = read_log(result)
    assert live[0]["mode"] == "live" and live[0]["mic"]
    assert replay[0]["mode"] == "offline" and replay[0]["mic"] is None
    for original, repeated in zip(live[2:-1], replay[2:-1], strict=True):
        assert original["source"] == repeated["source"]
        assert original["transcript"] == repeated["transcript"]
        assert original["actual"] == repeated["actual"]
