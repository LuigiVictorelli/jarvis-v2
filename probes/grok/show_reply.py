"""Show the latest Grok Bot reply once, without selecting a chat or sending input."""

import argparse
import time
from contextlib import contextmanager

import send
from overlay import overlay
from replies import stable_text
from window_state import snapshot


def display_seconds(body):
    return max(8, len(body.split()) / 3)


@contextmanager
def show_reply(root, recorder, window, prompt):
    result = stable_text(root, recorder, prompt)
    recorder.check()
    with overlay(result.body, window["work"], window["dpi"]) as hwnd:
        yield result, hwnd


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    recorder = send.Recorder()
    try:
        root = send.connect(recorder)
        window = snapshot(root.CurrentNativeWindowHandle)
        with show_reply(root, recorder, window, None) as (result, _):
            deadline = time.monotonic() + display_seconds(result.body)
            while time.monotonic() < deadline:
                recorder.pump()
                time.sleep(0.01)
    finally:
        recorder.finish()


if __name__ == "__main__":
    main()
