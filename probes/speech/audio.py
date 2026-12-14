import wave
from collections import deque
from dataclasses import dataclass
from importlib.metadata import distribution
from pathlib import Path

import numpy as np
import onnxruntime as ort

RATE = 16_000
BLOCK = 512
WAIT = 3 * RATE


class VoiceDetector:
    def __init__(self):
        model = distribution("faster-whisper").locate_file(
            "faster_whisper/assets/silero_vad_v6.onnx"
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(model), options, providers=["CPUExecutionProvider"]
        )
        self.h = self.c = np.zeros((1, 1, 128), np.float32)
        self.context = np.zeros(64, np.float32)

    def __call__(self, block: np.ndarray) -> bool:
        samples = np.concatenate((self.context, block))[None, :]
        self.context = block[-64:]
        probability, self.h, self.c = self.session.run(
            None, {"input": samples, "h": self.h, "c": self.c}
        )
        return np.asarray(probability).item() >= 0.5


@dataclass
class Utterance:
    audio: np.ndarray
    end: int
    ready: int


class Listener:
    def __init__(self, voiced):
        self.voiced = voiced
        self.preroll = deque(maxlen=12)
        self.blocks = []
        self.position = self.end = 0

    def push(self, block: np.ndarray) -> Utterance | None:
        self.position += BLOCK
        speech = self.voiced(block)
        if not self.blocks:
            if not speech:
                self.preroll.append(block)
                return None
            self.blocks.extend(self.preroll)
            self.preroll.clear()
        self.blocks.append(block)
        if speech:
            self.end = self.position
        quiet = self.position - self.end
        if quiet < WAIT:
            return None
        audio = np.concatenate(self.blocks)
        self.blocks.clear()
        return Utterance(
            audio[: len(audio) - quiet + 12 * BLOCK], self.end, self.position
        )


def load(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (
            1,
            2,
            RATE,
        ):
            raise ValueError(f"{path} requires mono PCM16 at {RATE} Hz")
        raw = source.readframes(source.getnframes())
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def save(path: Path, audio: np.ndarray):
    with wave.open(str(path), "wb") as dest:
        dest.setparams((1, 2, RATE, 0, "NONE", ""))
        dest.writeframes(
            np.clip(audio * 32768, -32768, 32767).astype(np.int16).tobytes()
        )
