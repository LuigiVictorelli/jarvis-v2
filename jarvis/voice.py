import logging
import time
from contextlib import closing
from enum import IntEnum
from functools import partial
from typing import NamedTuple

from probes.speech.turn import decide

logger = logging.getLogger(__name__)


class Phase(IntEnum):
    LISTENING = 0
    HEARD = 1
    SENDING = 2
    WAITING = 3
    PLAYING = 4
    OTHER = 5


class Update(NamedTuple):
    phase: Phase
    label: str
    reply: str | None = None


def listen(stream, detector, publish, label="Listening"):
    from probes.speech.audio import BLOCK, RATE, WAIT, Listener

    listener = Listener(detector)
    discard = 0
    with stream(
        samplerate=RATE, channels=1, blocksize=BLOCK, dtype="float32", latency="low"
    ) as mic:
        publish(Update(Phase.LISTENING, label))
        while True:
            block, overflow = mic.read(BLOCK)
            if overflow:
                discard = WAIT
                listener = Listener(detector)
            samples = block[:, 0].copy()
            if discard > 0:
                discard = WAIT if detector(samples) else discard - BLOCK
                continue
            turn = listener.push(samples)
            if turn is not None:
                return turn.audio
            if len(listener.blocks) * BLOCK > RATE * 60:
                discard = WAIT
                listener = Listener(detector)


class Chat:
    def __init__(self, replies, events):
        self.replies = replies
        self.events = events
        self.played = set()

    def exchange(self, bot, prompt, publish):
        publish(Update(Phase.SENDING, f"Sending to {bot}"))
        replies = self.replies
        send = replies.send
        guard = send.Guard()
        root = send.connect(guard)
        self.events.connected(guard.window)
        logger.info(
            "chat hwnd=%s pid=%s", root.CurrentNativeWindowHandle, root.CurrentProcessId
        )
        previous = send.send(root, guard, prompt, bot=bot, allow_repeat=True)
        publish(Update(Phase.WAITING, "Waiting for a reply"))
        result = send.wait_for(
            guard,
            partial(replies.reply, root, prompt, bot, previous=previous),
            "reply",
            timeout=120,
        )
        if isinstance(result, replies.TextReply):
            text = replies.stable_text(
                root, guard, prompt, bot, result=result, previous=previous
            )
            guard.check()
            publish(Update(Phase.OTHER, f"Reply from {bot}", text.body))
            return

        memo = tuple(result.GetRuntimeId())
        if not memo or memo in self.played:
            raise RuntimeError("Missing or repeated memo identity")
        self.played.add(memo)
        publish(Update(Phase.PLAYING, "Playing voice memo"))
        try:
            replies.play(root, guard, result, prompt, bot, previous=previous)
        except Exception:
            time.sleep(1)
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                guard.check()
                send.refresh(guard.document)
                buttons = send.controls(result, send.uia.UIA_ButtonControlTypeId)
                if not any(b.CurrentName == replies.PAUSE for b in buttons):
                    break
                time.sleep(0.25)
            raise
        logger.info("memo complete bot=%s", bot)


def route(transcript, grok_only, chat, publish):
    decision = decide(transcript)
    bot, prompt = decision.bot, decision.prompt
    if decision.kind == "ignore":
        logger.info("speech ignore transcript=%r", transcript)
        return
    if decision.kind != "route" or not bot or not prompt:
        logger.info("speech %s", decision.kind)
        return
    if grok_only and bot != "Grok Bot":
        logger.info("refused bot=%s", bot)
        return

    with chat.events.exchange(bot):
        chat.exchange(bot, prompt, publish)


def run(grok_only, events, publish):
    try:
        import sounddevice as sd

        from probes.grok import replies
        from probes.speech.audio import VoiceDetector
        from probes.speech.recognizer import Recognizer

        chat = Chat(replies, events)
        detector = VoiceDetector()
    except Exception:
        logger.exception("Voice initialization failed")
        publish(Update(Phase.OTHER, "Startup failed, see log"))
        return

    while True:
        try:
            with closing(Recognizer()) as worker:
                logger.info("speech worker pid=%s", worker.worker.pid)
                label = "Listening"
                while True:
                    listening_start = events.counts
                    audio = listen(sd.InputStream, detector, publish, label)
                    publish(Update(Phase.HEARD, "Heard you"))
                    events.report("listening ended", listening_start)
                    transcript, _ = worker.transcribe(audio)
                    label = "Listening again"
                    turn_start = events.counts
                    try:
                        route(transcript, grok_only, chat, publish)
                    except Exception:
                        logger.exception("Exchange failed")
                        label = "Listening again · Exchange failed, see log"
                    finally:
                        events.report("voice turn ended", turn_start)
        except Exception:
            logger.exception("Speech failed, restarting")
            publish(Update(Phase.OTHER, "Speech failed, retrying"))
            time.sleep(3)
