import logging
import time
from contextlib import closing
from functools import partial

from probes.speech.turn import decide

logger = logging.getLogger(__name__)


def listen(stream, detector):
    from probes.speech.audio import BLOCK, RATE, WAIT, Listener

    listener = Listener(detector)
    discard = 0
    with stream(samplerate=RATE, channels=1, blocksize=BLOCK, dtype="float32") as mic:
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

    def exchange(self, bot, prompt):
        replies = self.replies
        send = replies.send
        guard = send.Guard(lambda: self.events.foreground)
        root = send.connect(guard)
        logger.info(
            "chat hwnd=%s pid=%s", root.CurrentNativeWindowHandle, root.CurrentProcessId
        )
        send.send(root, guard, prompt, bot=bot)
        result = send.wait_for(
            guard, partial(replies.reply, root, prompt, bot), "reply"
        )
        if isinstance(result, replies.TextReply):
            text = replies.stable_text(root, guard, prompt, bot, result=result)
            guard.check()
            return text.body

        memo = tuple(result.GetRuntimeId())
        if not memo or memo in self.played:
            raise RuntimeError("Missing or repeated memo identity")
        self.played.add(memo)
        try:
            replies.play(root, guard, result, prompt, bot)
        except Exception:
            # A lost foreground guard can interrupt observation while audio continues.
            time.sleep(1)
            while True:
                buttons = send.controls(result, send.uia.UIA_ButtonControlTypeId)
                if not any(b.CurrentName == replies.PAUSE for b in buttons):
                    break
                time.sleep(0.25)
            raise
        logger.info("memo complete bot=%s", bot)
        return None


def route(transcript, grok_only, chat, show):
    decision = decide(transcript)
    bot, prompt = decision.bot, decision.prompt
    if decision.kind != "route" or not bot or not prompt:
        logger.info("speech %s", decision.kind)
        return
    if grok_only and bot != "Grok Bot":
        logger.info("refused bot=%s", bot)
        return

    with chat.events.exchange(bot):
        body = chat.exchange(bot, prompt)
        if body is not None:
            show(bot, body)


def run(grok_only, events, show):
    try:
        import sounddevice as sd

        from probes.grok import replies
        from probes.speech.audio import VoiceDetector
        from probes.speech.recognizer import Recognizer

        chat = Chat(replies, events)
        detector = VoiceDetector()
    except Exception:
        logger.exception("Voice initialization failed")
        return

    while True:
        try:
            with closing(Recognizer()) as worker:
                logger.info("listening grok_only=%s", grok_only)
                while True:
                    audio = listen(sd.InputStream, detector)
                    transcript, _ = worker.transcribe(audio)
                    try:
                        route(transcript, grok_only, chat, show)
                    except Exception:
                        logger.exception("Exchange failed")
        except Exception:
            logger.exception("Speech failed, restarting")
            time.sleep(3)
