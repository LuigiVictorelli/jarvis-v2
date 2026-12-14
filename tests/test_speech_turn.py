import pytest

from probes.speech.turn import Decision, Turn

IGNORE = Decision("ignore", None, None)


def decide(*utterances):
    machine = Turn()
    return [machine.accept(utterance) for utterance in utterances]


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
    assert decide(transcript) == [Decision("route", bot, "check the build")]


@pytest.mark.parametrize(
    "prompt",
    [
        "Rename getURL() to fetch_url, don't touch README.md!",
        ".env has  two spaces",
        "--verbose",
        "-5 plus 2?",
        'say "um"',
    ],
)
def test_prompt_is_verbatim(prompt):
    assert decide(f"Claudia, {prompt}") == [Decision("route", "Claudia", prompt)]


def test_comma_keeps_old_in_the_prompt():
    assert decide("Renfield, old logs can go") == [
        Decision("route", "Renfield", "old logs can go")
    ]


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
        "um",
        "",
    ],
)
def test_unaddressed_is_ignored(transcript):
    assert decide(transcript) == [IGNORE]


@pytest.mark.parametrize(
    "utterances",
    [
        ["Jarvis, never mind"],
        ["Jarvis, check the build. Nevermind."],
        ["Jarvis, check the build, um", "never mind"],
        ["Jarvis, never mind, um"],
    ],
)
def test_never_mind_cancels_addressed_speech(utterances):
    assert decide(*utterances)[-1] == Decision("cancel")


def test_never_mind_inside_a_prompt_is_not_a_cancel():
    prompt = "never mind the warnings, check the build"
    assert decide(f"Jarvis, {prompt}") == [Decision("route", "Jarvis", prompt)]


@pytest.mark.parametrize("filler", ["um", "Um.", "ummm", "UMMM...", "um, um"])
def test_trailing_um_holds_the_floor(filler):
    assert decide(f"Jarvis, check the {filler}", filler, "build on main") == [
        None,
        None,
        Decision("route", "Jarvis", "check the build on main"),
    ]


def test_um_inside_an_utterance_does_not_hold():
    assert decide("Jarvis, play um the album") == [
        Decision("route", "Jarvis", "play um the album")
    ]


def test_headset_hold_transcribed_as_uh():
    assert decide("Jarvis, remind me to, uh...", "buy some milk.") == [
        None,
        Decision("route", "Jarvis", "remind me to buy some milk."),
    ]
    for prompt in ["uh, go ahead", "say 'uh'", "read the word huh"]:
        assert decide(f"Jarvis, {prompt}") == [Decision("route", "Jarvis", prompt)]


def test_a_hold_survives_noise_and_keeps_its_addressee():
    assert decide("Samwise, tell, um", "...", "Claudia the news.", "continue") == [
        None,
        None,
        Decision("route", "samwise", "tell Claudia the news."),
        IGNORE,
    ]


def test_bare_name_does_not_capture_another_command():
    assert decide("Jarvis.", "Claudia is waiting on the build") == [
        IGNORE,
        Decision("route", "Claudia", "is waiting on the build"),
    ]


def test_turn_ends_with_its_decision():
    assert decide(
        "Jarvis, um", "never mind", "check the build", "Claudia, check the build"
    ) == [
        None,
        Decision("cancel"),
        IGNORE,
        Decision("route", "Claudia", "check the build"),
    ]
