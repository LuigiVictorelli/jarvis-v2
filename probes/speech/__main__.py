import argparse
import json
import re
from contextlib import closing
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from queue import Queue
from time import perf_counter, sleep

import numpy as np
import sounddevice as sd

from .audio import BLOCK, RATE, WAIT, Listener, VoiceDetector, load, save
from .metrics import Meter, summary
from .recognizer import Recognizer
from .turn import Decision, Turn

SCRIPT = json.loads(Path(__file__).with_name("script.json").read_text())
ROOT = Path(".speech")


def words(text):
    return re.findall(r"[\w']+", text.casefold())


def compare(line, decision: Decision | None):
    expected = {
        "kind": line.get("kind", "route"),
        "bot": line.get("bot"),
        "prompt": line.get("prompt"),
    }
    actual = (
        asdict(decision) if decision else {"kind": "hold", "bot": None, "prompt": None}
    )
    correct = (
        actual["kind"] == expected["kind"]
        and actual["bot"] == expected["bot"]
        and words(actual["prompt"] or "") == words(expected["prompt"] or "")
    )
    return {
        "expected": expected,
        "actual": actual,
        "words_match": correct,
        "pass": actual == expected,
    }


def replay(audio):
    padded = np.pad(audio, (0, WAIT + BLOCK * 2 - (len(audio) + WAIT) % BLOCK))
    start = perf_counter()
    for i, block in enumerate(padded.reshape(-1, BLOCK)):
        due = start + (i + 1) * BLOCK / RATE
        sleep(max(0, due - perf_counter()))
        yield block, due


def microphone(captured=None):
    queue = Queue()

    def capture(data, frames, clock, status):
        end = perf_counter()
        queue.put((data[:, 0].copy(), end, str(status)))

    with sd.InputStream(
        samplerate=RATE,
        channels=1,
        blocksize=BLOCK,
        dtype="float32",
        latency="low",
        callback=capture,
    ):
        if captured is not None:
            print("Speak now", flush=True)
        for _ in range(30 * RATE // BLOCK):
            block, end, error = queue.get(timeout=2)
            if error:
                raise RuntimeError(error)
            if captured is not None:
                captured.append(block)
            yield block, end


def trial(blocks, listener, worker, turn) -> tuple[dict, Decision | None]:
    speech_end = None
    for block, timestamp in blocks:
        utterance = listener.push(block)
        if listener.position == listener.end:
            speech_end = timestamp
        if utterance is None:
            continue
        assert speech_end is not None
        quiet = (utterance.ready - utterance.end) / RATE
        context = turn.context
        heard, decode_ms = worker.transcribe(utterance.audio, context)
        decision = turn.accept(heard)
        latency = perf_counter() - speech_end - WAIT / RATE
        return {
            "transcript": heard,
            "context": context,
            "vad_end_sample": utterance.end,
            "quiet_ms": round(quiet * 1000),
            "decode_ms": round(decode_ms, 2),
            "latency_ms": round(latency * 1000, 2),
        }, decision
    return {"error": "No completed utterance"}, None


def run(
    folder: Path,
    live: bool,
    worker: Recognizer,
    detector: VoiceDetector,
    meter: Meter,
    log,
):
    turn = Turn()
    for index, line in enumerate(SCRIPT):
        path = folder / f"{index}.wav"
        listener = Listener(detector)
        captured = []
        wave_end = None
        if live:
            print(f"\n{index + 1}/{len(SCRIPT)}  {line['say']}", flush=True)
            blocks = microphone(captured)
        else:
            audio = load(path)
            if folder.name in {"David", "Zira"}:
                active = np.flatnonzero(np.abs(audio) > 0.003)
                if active.size:
                    wave_end = int(active[-1]) + 1
            blocks = replay(audio)

        with closing(blocks):
            result, decision = trial(blocks, listener, worker, turn)
        if live:
            save(path, np.concatenate(captured))
        elif "vad_end_sample" in result and wave_end is not None:
            offset = (result["vad_end_sample"] - wave_end) * 1000 / RATE
            result["waveform_latency_ms"] = round(result["latency_ms"] + offset, 2)
        if worker.worker.pid != meter.worker.pid:
            assert worker.worker.pid is not None
            meter.attach(worker.worker.pid)
        row = {
            "source": folder.name,
            "line": index + 1,
            "say": line["say"],
            "transcript_words_match": words(result.get("transcript", ""))
            == words(line["say"]),
            **result,
            **compare(line, decision),
            **meter.sample(),
        }
        if "error" in row:
            row.update(actual=None, words_match=False, **{"pass": False})
        log(row)
        yield row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["live", "offline"])
    parser.add_argument("folders", type=Path, nargs="*")
    args = parser.parse_args()
    live = args.mode == "live"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output = ROOT / f"{args.mode}-{stamp}"
    output.mkdir(parents=True)
    folders = [output] if live else args.folders or [ROOT / "David", ROOT / "Zira"]
    print(f"Log in {output}. Loading local medium.en...", flush=True)
    with (output / "decisions.jsonl").open("x", encoding="utf-8") as stream:

        def log(row):
            message = json.dumps(row)
            print(message, file=stream, flush=True)
            print(message, flush=True)

        detector = VoiceDetector()
        with closing(Recognizer()) as worker:
            worker.transcribe(np.zeros(RATE, np.float32))
            assert worker.worker.pid is not None
            with closing(Meter(worker.worker.pid)) as meter:
                log(
                    {
                        "mode": args.mode,
                        "device": "cuda",
                        "compute": "int8_float32",
                        "model": "medium.en",
                        "block": BLOCK,
                        "rate": RATE,
                        "mic": sd.query_devices(kind="input")["name"] if live else None,
                    }
                )
                if live:
                    print("Stay quiet for 10 seconds. Wait for Speak now.", flush=True)
                    with closing(microphone()) as mic:
                        log({"idle": meter.idle(Listener(detector), mic)})
                else:
                    log({"idle": meter.idle(Listener(detector))})
                rows = [
                    row
                    for folder in folders
                    for row in run(folder, live, worker, detector, meter, log)
                ]
                report = summary(rows)
                log({"summary": report, "restarts": worker.restarts})
                return int(report["failures"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
