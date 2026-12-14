import os
import sysconfig
from multiprocessing import get_context
from multiprocessing.connection import Connection
from pathlib import Path
from time import perf_counter

import numpy as np

HINT = "Grok Bot, Samwise, Claudia, Renfield, Renfield old, Jarvis. Um, um, um."


def recognize(pipe: Connection) -> None:
    for folder in (Path(sysconfig.get_path("purelib")) / "nvidia").glob("*/bin"):
        os.environ["PATH"] = str(folder) + os.pathsep + os.environ["PATH"]
    from faster_whisper import WhisperModel

    model = WhisperModel(
        "medium.en", device="cuda", compute_type="int8_float32", local_files_only=True
    )
    pipe.send((model.model.device, model.model.compute_type))
    while (request := pipe.recv()) is not None:
        audio, context = request
        start = perf_counter()
        segments, _ = model.transcribe(
            audio,
            language="en",
            beam_size=5,
            temperature=0.0,
            initial_prompt=f"{HINT} {context}".strip(),
        )
        text = "".join(segment.text for segment in segments).strip()
        pipe.send((text, (perf_counter() - start) * 1000))


class Recognizer:
    def __init__(self, target=recognize, timeout: float = 30):
        self.target = target
        self.timeout = timeout
        self.restarts = 0
        self._start()

    def _start(self):
        ctx = get_context("spawn")
        self.pipe, child = ctx.Pipe()
        self.worker = ctx.Process(target=self.target, args=(child,), daemon=True)
        self.worker.start()
        child.close()
        try:
            if self._receive() != ("cuda", "int8_float32"):
                raise RuntimeError("Expected cuda/int8_float32")
        except Exception:
            self.close()
            raise

    def _receive(self):
        if not self.pipe.poll(self.timeout):
            raise TimeoutError("Whisper worker timed out")
        return self.pipe.recv()

    def transcribe(self, audio: np.ndarray, context: str = "") -> tuple[str, float]:
        for attempt in range(2):
            try:
                self.pipe.send((audio, context))
                return self._receive()
            except (EOFError, OSError):
                self.close()
                if attempt:
                    raise
                self.restarts += 1
                self._start()
        raise RuntimeError("Whisper retry exhausted")

    def close(self):
        if self.worker.is_alive():
            try:
                self.pipe.send(None)
            except OSError:
                pass
            self.worker.join(1)
        self.pipe.close()
        if self.worker.is_alive():
            self.worker.kill()
        self.worker.join()
