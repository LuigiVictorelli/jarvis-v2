import statistics
from time import perf_counter, sleep

import numpy as np
import psutil
import win32pdh as pdh

from .audio import BLOCK, RATE, Listener


class Meter:
    def __init__(self, pid: int):
        self.parent = psutil.Process()
        self.query = pdh.OpenQuery()
        self.memory = pdh.AddCounter(
            self.query, r"\GPU Process Memory(*)\Dedicated Usage"
        )
        self.engines = pdh.AddCounter(
            self.query, r"\GPU Engine(*)\Utilization Percentage"
        )
        self.attach(pid)

    def attach(self, pid: int):
        self.worker = psutil.Process(pid)
        self.prefix = f"pid_{pid}_"
        pdh.CollectQueryData(self.query)

    def _worker_values(self, counter):
        data = pdh.GetFormattedCounterArray(counter, pdh.PDH_FMT_DOUBLE)
        values = [value for name, value in data.items() if name.startswith(self.prefix)]
        if not values:
            raise RuntimeError(f"Missing GPU counters for worker {self.worker.pid}")
        return values

    def sample(self):
        pdh.CollectQueryData(self.query)
        return {
            "dedicated_mib": round(sum(self._worker_values(self.memory)) / 2**20, 2),
            "gpu_max_engine_pct": round(max(self._worker_values(self.engines)), 3),
        }

    def idle(self, listener: Listener, mic=None):
        block = np.zeros(BLOCK, np.float32)
        windows = []
        for _ in range(5):
            window_start = listener.position
            self.parent.cpu_percent()
            self.worker.cpu_percent()
            self.sample()
            start = perf_counter()
            for i in range(64):
                if mic is None:
                    sleep(max(0, start + (i + 1) * BLOCK / RATE - perf_counter()))
                else:
                    block, _ = next(mic)
                listener.push(block)
            cpu = self.parent.cpu_percent() + self.worker.cpu_percent()
            windows.append(
                {
                    "cpu_one_core_pct": round(cpu, 1),
                    "speech_detected": listener.end > window_start,
                    **self.sample(),
                }
            )
        return windows

    def close(self):
        pdh.CloseQuery(self.query)


def percentiles(times):
    if not times:
        return None
    return {
        "min": min(times),
        "p50": round(statistics.median(times), 2),
        "p95": round(float(np.percentile(times, 95)), 2),
        "max": max(times),
    }


def summary(rows):
    final = [r for r in rows if r["actual"] and r["actual"]["kind"] != "hold"]
    holds = [r for r in rows if r["actual"] and r["actual"]["kind"] == "hold"]
    return {
        "checks": len(rows),
        "failures": sum(not row["pass"] for row in rows),
        "prompt_or_route_errors": sum(not row["words_match"] for row in rows),
        "transcript_word_differences": sum(
            not row["transcript_words_match"] for row in rows
        ),
        "decisions": len(final),
        "hold_ms": [r["latency_ms"] for r in holds],
        "max_sampled_mib": max(row["dedicated_mib"] for row in rows),
        "latency_ms": percentiles([r["latency_ms"] for r in final]),
        "waveform_latency_ms": percentiles(
            [r["waveform_latency_ms"] for r in final if "waveform_latency_ms" in r]
        ),
        "decode_ms": percentiles([r["decode_ms"] for r in final]),
    }
