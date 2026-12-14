import re
from dataclasses import dataclass
from typing import Literal

SPOKEN = {
    "Grok Bot": r"Grok[\s,.-]*Bot",
    "samwise": "samwise",
    "Claudia": "Claudia",
    "Renfield (old)": r"Renfield(?:[\s-]+old|\s*\(old\)|,\s*old(?=,))",
    "Renfield": "Renfield",
    "Jarvis": "Jarvis",
}
PAUSE = r"[\s,.:;!?…—–]"
ADDRESS = [
    (
        re.compile(
            rf"[\s.…—–-]*{spoken}(?:$|\s+|[,;:!?…—–]+\s*|\.+(?=\s|$)\s*)",
            re.IGNORECASE,
        ),
        bot,
    )
    for bot, spoken in SPOKEN.items()
]
CANCEL = re.compile(rf"\bnever[\s,-]*mind{PAUSE}*$", re.IGNORECASE)


@dataclass(frozen=True)
class Decision:
    kind: Literal["route", "cancel", "ignore"]
    bot: str | None = None
    prompt: str | None = None


def decide(transcript: str) -> Decision:
    for pattern, bot in ADDRESS:
        if not (match := pattern.match(transcript)):
            continue
        prompt = transcript[match.end() :].strip()
        if not prompt:
            return Decision("ignore")
        if CANCEL.search(prompt):
            return Decision("cancel")
        return Decision("route", bot, prompt)
    return Decision("ignore")
