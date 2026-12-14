import json
from dataclasses import asdict
from pathlib import Path

import pytest

from probes.speech.metrics import summary
from probes.speech.turn import Turn

SPEECH = Path(__file__).parents[1] / "probes" / "speech"


def read_log(name):
    return [json.loads(line) for line in (SPEECH / name).read_text().splitlines()]


@pytest.mark.parametrize(
    "name", ["headset-replay.jsonl", "live.jsonl", "live-replay.jsonl"]
)
def test_headset_decisions_and_measurements(name):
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
    assert report["summary"]["decisions"] == 9
    script = json.loads((SPEECH / "script.json").read_text())
    turn = Turn()
    for index, (entry, row) in enumerate(zip(script, rows, strict=True), 1):
        assert row["line"] == index
        assert row["say"] == entry["say"]
        assert row["quiet_ms"] == 3008
        assert row["latency_ms"] > 0
        assert row["context"] == turn.context
        expected = {
            "kind": entry.get("kind", "route"),
            "bot": entry.get("bot"),
            "prompt": entry.get("prompt"),
        }
        decision = turn.accept(row["transcript"])
        actual = (
            asdict(decision)
            if decision
            else {"kind": "hold", "bot": None, "prompt": None}
        )
        assert row["pass"]
        assert actual == row["actual"] == row["expected"] == expected


def test_replay_reproduces_the_live_reading():
    live = read_log("live.jsonl")
    replay = read_log("live-replay.jsonl")
    assert live[0]["mode"] == "live" and live[0]["mic"]
    assert replay[0]["mode"] == "offline" and replay[0]["mic"] is None
    for original, repeated in zip(live[2:-1], replay[2:-1], strict=True):
        assert original["source"] == repeated["source"]
        assert original["transcript"] == repeated["transcript"]
        assert original["actual"] == repeated["actual"]
