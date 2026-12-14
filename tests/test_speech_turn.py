import pytest

from probes.speech.turn import Decision, decide

IGNORE = Decision("ignore")


@pytest.mark.parametrize(
    ("transcript", "bot"),
    [
        ("Grok Bot, check the build", "Grok Bot"),
        ("Grokbot, check the build", "Grok Bot"),
        ("grok bot check the build", "Grok Bot"),
        ("Samwise. check the build", "samwise"),
        ("CLAUDIA: check the build", "Claudia"),
        ("Renfield, check the build", "Renfield"),
        ("renfield old, check the build", "Renfield (old)"),
        ("Renfield (old), check the build", "Renfield (old)"),
        ("Jarvis check the build", "Jarvis"),
        ("  jarvis! check the build", "Jarvis"),
    ],
)
def test_leading_name_routes(transcript, bot):
    assert decide(transcript) == Decision("route", bot, "check the build")


@pytest.mark.parametrize(
    "prompt",
    [
        "Rename getURL() to fetch_url, don't touch README.md!",
        ".env has  two spaces",
        "--verbose",
        "-5 plus 2?",
        'say "hello"...',
    ],
)
def test_prompt_is_verbatim(prompt):
    assert decide(f"Claudia, {prompt}") == Decision("route", "Claudia", prompt)


def test_comma_keeps_old_in_the_prompt():
    assert decide("Renfield, old logs can go") == Decision(
        "route", "Renfield", "old logs can go"
    )


@pytest.mark.parametrize(
    "transcript",
    [
        "check the build",
        "I asked Jarvis to check the build",
        "Jarvis's build is broken",
        "Jarvis.py crashed",
        "Jarvis-v2 is broken",
        "Jarvisa check the build",
        "Grok check the build",
        "Samwize check the build",
        "Renfeld check the build",
        "never mind",
        "Jarvis.",
        "",
    ],
)
def test_unaddressed_is_ignored(transcript):
    assert decide(transcript) == IGNORE


@pytest.mark.parametrize(
    "transcript",
    ["Jarvis, never mind", "Jarvis, check the build. Nevermind."],
)
def test_never_mind_cancels_addressed_speech(transcript):
    assert decide(transcript) == Decision("cancel")


def test_never_mind_inside_a_prompt_is_not_a_cancel():
    prompt = "never mind the warnings, check the build"
    assert decide(f"Jarvis, {prompt}") == Decision("route", "Jarvis", prompt)


def test_each_utterance_needs_its_own_address():
    assert decide("Jarvis, check the...") == Decision("route", "Jarvis", "check the...")
    assert decide("build on main") == IGNORE
    assert decide("Claudia, continue") == Decision("route", "Claudia", "continue")
