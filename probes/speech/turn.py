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
FILLER = re.compile(rf"(?:\bu+(?:m+|h+){PAUSE}*)+$", re.IGNORECASE)
CANCEL = re.compile(rf"\bnever[\s,-]*mind{PAUSE}*$", re.IGNORECASE)


@dataclass(frozen=True)
class Decision:
    kind: Literal["route", "cancel", "ignore"]
    bot: str | None = None
    prompt: str | None = None


class Turn:
    def __init__(self) -> None:
        self._held: tuple[str, list[str]] | None = None

    @property
    def context(self) -> str:
        if not self._held:
            return ""
        bot, parts = self._held
        return f"{bot}, {' '.join(parts)}," if parts else f"{bot},"

    def accept(self, transcript: str) -> Decision | None:
        if self._held:
            if not re.search(r"\w", transcript):
                return None
            bot, parts = self._held
            said = transcript
        else:
            for pattern, bot in ADDRESS:
                if match := pattern.match(transcript):
                    break
            else:
                return Decision("ignore")
            parts = []
            said = transcript[match.end() :]

        filler = FILLER.search(said)
        if filler:
            said = said[: filler.start()].rstrip(" ,")
        if CANCEL.search(said):
            self._held = None
            return Decision("cancel")
        if said := said.strip():
            parts.append(said)
        if filler:
            self._held = bot, parts
            return None
        self._held = None
        if not parts:
            return Decision("ignore")
        return Decision("route", bot, " ".join(parts))
