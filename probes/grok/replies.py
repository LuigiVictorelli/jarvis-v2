import argparse
import json
import logging
import re
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import NamedTuple

if __package__:
    from . import send
    from .send import BOT, MAIN, controls, log, uia, wait_for
else:
    import send
    from send import BOT, MAIN, controls, log, uia, wait_for

PLAY = "Play voice memo"
PAUSE = "Pause voice memo"
logger = logging.getLogger(__name__)


class TextReply(NamedTuple):
    body: str
    group: str


def _text(element):
    pattern = element.GetCurrentPattern(uia.UIA_TextPatternId)
    if not pattern:
        return None
    document = pattern.QueryInterface(uia.IUIAutomationTextPattern).DocumentRange
    return document.GetText(-1)


def _join_fields(source, fields):
    offset = 0
    parts = []
    for field in fields:
        text = _text(field)
        if not text:
            return None
        if not text.isspace():
            words = r"\s+".join(map(re.escape, text.split()))
            match = re.compile(r"(\s*)" + words).match(source, offset)
            if not match:
                return None
            if parts and not parts[-1][-1].isspace() and not text[0].isspace():
                parts.append(match[1])
            offset = match.end()
        parts.append(text)

    return "".join(parts)


def _body(group, fields, expected, bot):
    document = _text(group) if len(fields) > 1 else None
    if document is not None and document.split() != expected.split():
        document = re.sub(rf"^{re.escape(bot)}(?:\r\n|\s)", "", document, count=1)
        if document.split() != expected.split():
            return None
    body = (
        _text(fields[0])
        if len(fields) == 1
        else _join_fields(document or expected, fields)
    )
    if not body or body.split() != expected.split():
        return None
    if document is not None and len(document.splitlines()) >= len(body.splitlines()):
        body = document
    if len(expected.splitlines()) > len(body.splitlines()):
        return expected
    return body


def reply(root, prompt, bot=BOT, *, previous=()):
    target = MAIN if bot == BOT else bot
    if not send.selected(root, target):
        raise RuntimeError("Conversation changed during reply")
    if not send.ready_entry(root, target):
        return None
    rows = []
    for group in controls(root, uia.UIA_GroupControlTypeId):
        classes = group.CurrentClassName.split()
        if "sand-virtual-transcript__row" in classes:
            rows.append((group.CurrentName, []))
        elif rows and (
            "sand-message" in classes or group.CurrentName == bot + " voice memo"
        ):
            rows[-1][1].append(group)
    if len(rows) < 2:
        return None
    (author, sent), (speaker, received) = rows[-2:]
    if not (
        author.startswith("You ")
        and len(sent) == 1
        and sent[0].CurrentName.startswith("You ")
        and (prompt is None or sent[0].CurrentName == "You " + prompt)
        and (not previous or send.message_id(sent[0]) not in previous)
        and speaker.startswith(bot + " ")
        and len(received) == 1
        and not received[0].CurrentIsOffscreen
    ):
        return None
    group = received[0]
    name = group.CurrentName
    if "sand-message" in group.CurrentClassName.split():
        fields = controls(group, uia.UIA_TextControlTypeId)
        if (
            len(fields) < 2
            or fields[0].CurrentName != bot
            or not name.startswith(bot + " ")
        ):
            return None
        body = _body(group, fields[1:], name.removeprefix(bot + " "), bot)
        if body and body.strip() and group.CurrentName == name:
            return TextReply(body, name)
    elif name == bot + " voice memo":
        return group
    return None


def stable_text(root, recorder, prompt, bot=BOT, *, result=None, previous=()):
    def read():
        return reply(root, prompt, bot, previous=previous)

    if result is None:
        result = wait_for(recorder, read, "text reply")
    if not isinstance(result, TextReply):
        raise TypeError("Expected a text reply, received a voice memo")
    time.sleep(0.4)
    if wait_for(recorder, read, "stable reply") != result:
        raise RuntimeError("Reply changed after idle")
    return result


class _MemoSample(NamedTuple):
    position_ms: float
    duration_ms: float

    @property
    def advancing(self):
        return self.position_ms > 0


def play(root, recorder, group, prompt, bot=BOT, *, previous=()):
    buttons = controls(group, uia.UIA_ButtonControlTypeId)
    (button,) = [b for b in buttons if b.CurrentName == PLAY]
    if "Playback speed 1x" not in [b.CurrentName for b in buttons]:
        raise RuntimeError("Need normal playback speed")
    action = send.MSAAControl(recorder, button)
    current = reply(root, prompt, bot, previous=previous)
    if (
        not current
        or isinstance(current, TextReply)
        or not send.client.CompareElements(current, group)
    ):
        raise RuntimeError("Memo changed")
    if button.CurrentName != PLAY:
        raise RuntimeError("Player state changed")
    recorder.check()
    log(f"DoDefaultAction {PLAY!r} speed=1x")
    logger.info("memo play speed=1x")
    play_time = time.monotonic()
    action.DoDefaultAction()

    last: _MemoSample | None = None

    def progress():
        nonlocal last
        state = button.CurrentName
        sliders = controls(group, uia.UIA_SliderControlTypeId)
        if state == PLAY and not sliders and last:
            logger.info(
                "memo idle elapsed_ms=%.0f", (time.monotonic() - play_time) * 1000
            )
            if not last.advancing or last.duration_ms - last.position_ms > 250:
                raise RuntimeError("Playback stopped early")
            return True
        if state != PAUSE or not sliders:
            return False
        (slider,) = sliders
        if slider.CurrentName != "Voice memo position":
            raise RuntimeError("Unexpected slider")
        value = slider.GetCurrentPattern(uia.UIA_RangeValuePatternId).QueryInterface(
            uia.IUIAutomationRangeValuePattern
        )
        sample = _MemoSample(value.CurrentValue, value.CurrentMaximum)
        if sample == last:
            return False
        position, length = sample
        logger.info(
            "memo elapsed_ms=%.0f position_ms=%s duration_ms=%s",
            (time.monotonic() - play_time) * 1000,
            position,
            length,
        )
        if last and last.advancing:
            if position < last.position_ms or length != last.duration_ms:
                raise RuntimeError("Memo reset or changed")
        elif length <= 0:
            return False
        elif not 0 <= position <= 250:
            raise RuntimeError("Missed start of memo")
        log(f"player={state!r} position_ms={position:g} duration_ms={length:g}")
        last = sample
        return False

    def started():
        progress()
        if last and last.advancing:
            return last.duration_ms

    duration_ms = wait_for(recorder, started, "playback start", interval=0.035)
    wait_for(
        recorder,
        progress,
        "playback completion",
        interval=0.035,
        timeout=duration_ms / 1000 + 5,
    )
    recorder.check()
    log(f"player={PLAY!r} slider=absent")


@contextmanager
def audio(recorder, pid, path):
    stop = path.with_name(f"{path.name}.{uuid.uuid4().hex}.stop")
    with (
        path.open("x", encoding="utf-8") as output,
        subprocess.Popen(
            [
                sys.executable,
                Path(__file__).with_name("audio_meter.py"),
                "--pid",
                str(pid),
                "--stop-file",
                stop,
            ],
            stdout=output,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as meter,
    ):

        def ready():
            if meter.poll() is not None:
                raise RuntimeError("Audio recorder failed")
            return " sample " in path.read_text(encoding="utf-8")

        try:
            wait_for(recorder, ready, "audio recorder")
            yield
        finally:
            try:
                stop.touch(exist_ok=False)
                meter.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                meter.kill()
                raise
            finally:
                stop.unlink(missing_ok=True)
        if meter.returncode:
            raise RuntimeError("Audio recorder failed")


def main():
    from window_state import snapshot

    parser = argparse.ArgumentParser()
    parser.add_argument("--audio-log", required=True, type=Path)
    args = parser.parse_args()
    recorder = send.Recorder()
    try:
        root = send.connect(recorder)
        hwnd = root.CurrentNativeWindowHandle
        with audio(recorder, root.CurrentProcessId, args.audio_log):
            played = set()
            for n in range(1, 5):
                request = (
                    "reply ok"
                    if n % 2
                    else "reply with a voice memo saying testing one two three"
                )
                prompt = f"jarvis test {uuid.uuid4().hex[:10]}, {request}"
                recorder.check()
                log(f"run={n}/4 hwnd={recorder.start} events={len(recorder.events)}")
                before = snapshot(hwnd)
                log("before=" + json.dumps(before, separators=(",", ":")))
                send.send(root, recorder, prompt)
                result = wait_for(
                    recorder, partial(reply, root, prompt), "Grok Bot reply"
                )
                if isinstance(result, TextReply):
                    log(f"reply=text body={result.body!a} group={result.group!a}")
                    if not n % 2 or result.body != "ok":
                        raise RuntimeError("Unexpected text reply")
                else:
                    memo = tuple(result.GetRuntimeId())
                    log(f"reply=voice group={result.CurrentName!r} id={memo}")
                    if n % 2 or not memo or memo in played:
                        raise RuntimeError("Unexpected or repeated memo")
                    played.add(memo)
                    play(root, recorder, result, prompt)
                recorder.check()
                after = snapshot(hwnd)
                log("after=" + json.dumps(after, separators=(",", ":")))
                if after != before:
                    raise RuntimeError("Grok Bot window changed during exchange")
                log(f"complete={n}")
            time.sleep(2)
    finally:
        recorder.finish()
    recorder.check()
    log("PASS runs=4 text=2 voice=2 events=0")


if __name__ == "__main__":
    main()
