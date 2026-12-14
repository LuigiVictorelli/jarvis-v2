import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PROMPT = "unique request 42"
BOT = "Grok Bot"
ROW = "sand-virtual-transcript__row"


def element(name, kind="sand-message", text=None):
    pattern = SimpleNamespace(DocumentRange=SimpleNamespace(GetText=lambda limit: text))
    return SimpleNamespace(
        CurrentName=name,
        CurrentClassName=kind,
        CurrentIsOffscreen=False,
        GetCurrentPattern=lambda key: (
            SimpleNamespace(QueryInterface=lambda interface: pattern)
            if text is not None
            else None
        ),
    )


@pytest.fixture
def chat(monkeypatch):
    uia = SimpleNamespace(
        UIA_GroupControlTypeId="groups",
        UIA_TextControlTypeId="fields",
        UIA_TextPatternId=1,
        IUIAutomationTextPattern=object,
    )
    send = SimpleNamespace(
        BOT=BOT,
        MAIN="Grok Bot, Main Bot",
        selected=lambda root, name: root.selected == name,
        ready_entry=lambda root, name: root.idle and root.selected == name,
        message_id=lambda group: group.identity,
        controls=getattr,
        uia=uia,
        log=None,
        wait_for=None,
    )
    monkeypatch.setitem(sys.modules, "send", send)
    monkeypatch.setitem(sys.modules, "window_state", SimpleNamespace(snapshot=None))
    probe = Path(__file__).parents[1] / "probes" / "grok" / "replies.py"
    replies = runpy.run_path(str(probe))
    return SimpleNamespace(
        selected=send.MAIN,
        idle=True,
        groups=[
            element("You 12:01", ROW),
            element("You " + PROMPT),
            element("Grok Bot 12:02", ROW),
        ],
        reply=replies["reply"],
        TextReply=replies["TextReply"],
    )


def message(name, *parts, document=None):
    group = element(BOT + " " + name, text=document)
    group.fields = [element(BOT), *(element(part, text=part) for part in parts)]
    return group


@pytest.mark.parametrize(
    ("name", "parts", "document", "body"),
    [
        ("ok", ["ok"], None, "ok"),
        ("One\nTwo", ["One Two"], None, "One\nTwo"),
        ("Olá, 世界! 👋", ["Olá,\r\n\r\n  世界! 👋"], None, "Olá,\r\n\r\n  世界! 👋"),
        ("A B.", ["A", "B", "."], "Grok Bot\nA\n\nB.", "A\n\nB."),
        ("A B.", ["A\n\n", "B", "."], None, "A\n\nB."),
        ("A B C", ["A\n\nB", "C"], None, "A\n\nB C"),
        ("A B C", ["A\n\nB", "C"], "Grok Bot A B C", "A\n\nB C"),
        ("A B C", ["A B", "C"], "A\r\n\r\nB C", "A\r\n\r\nB C"),
        ("Try getURL()!", ["Try", "get", "URL", "()!"], None, "Try getURL()!"),
        ("One\n\nTwo", ["One", "Two"], None, "One\n\nTwo"),
    ],
)
def test_complete_reply(chat, name, parts, document, body):
    chat.groups.append(message(name, *parts, document=document))
    result = chat.reply(chat, PROMPT)
    assert isinstance(result, chat.TextReply)
    assert result == (body, "Grok Bot " + name)


@pytest.mark.parametrize(
    "group",
    [
        message("ok"),
        message(" ", "\n"),
        message("old", "new"),
        message("one two", "one"),
        message("one two", "one", ""),
        message("one two", "one", "two!"),
        message("one two", "one", "two", "12:02"),
        message("one two", "one", "two", document="Grok Bot one"),
        message("one two", "one", "old", document="Grok Bot one two"),
        message("one two", "one", "two", document=f"You {PROMPT}\nGrok Bot one two"),
    ],
)
def test_rejects_incomplete_or_unrelated_text(chat, group):
    chat.groups.append(group)
    assert chat.reply(chat, PROMPT) is None


def test_rejects_message_that_changes_during_capture(chat):
    group = message("first", "first")
    chat.groups.append(group)
    read = group.fields[1].GetCurrentPattern

    def change_message(key):
        group.CurrentName = "Grok Bot first and second"
        return read(key)

    group.fields[1].GetCurrentPattern = change_message
    assert chat.reply(chat, PROMPT) is None


def test_requires_pinned_idle_bot_and_exact_final_pair(chat):
    group = message("ok", "ok")
    chat.groups.append(group)
    assert chat.reply(chat, "unique request") is None
    chat.selected = BOT
    with pytest.raises(RuntimeError):
        chat.reply(chat, PROMPT)
    chat.selected = "Grok Bot, Main Bot"
    chat.idle = False
    assert chat.reply(chat, PROMPT) is None
    chat.idle = True
    group.fields[0].CurrentName = "Other"
    assert chat.reply(chat, PROMPT) is None
    group.fields[0].CurrentName = BOT
    chat.groups.append(element("You 12:03", ROW))
    assert chat.reply(chat, PROMPT) is None


def test_voice_memo_keeps_its_identity(chat):
    memo = element("Grok Bot voice memo", "player")
    chat.groups.append(memo)
    assert chat.reply(chat, PROMPT) is memo


@pytest.mark.parametrize(
    "answer", [message("old", "old"), element("Grok Bot voice memo", "player")]
)
def test_repeated_turn_never_displays_or_plays_the_previous_answer(chat, answer):
    chat.groups.append(answer)
    chat.groups[1].identity = (42, 7)
    previous = {(42, 7)}
    assert chat.reply(chat, PROMPT, previous=previous) is None
    chat.groups[1].identity = (42, 8)
    assert chat.reply(chat, PROMPT, previous=previous) is not None


def test_read_only_latest_still_requires_a_grok_bot_reply_to_the_user(chat):
    chat.groups.append(message("Rain falls. Mist rises.", "Rain falls.\nMist rises."))
    assert chat.reply(chat, None).body == "Rain falls.\nMist rises."
    assert chat.reply(chat, "a different prompt") is None
    chat.groups[1].CurrentName = "Other bot text"
    assert chat.reply(chat, None) is None


def test_named_chat_requires_matching_author_and_selection(chat):
    chat.selected = "Renfield (old)"
    chat.groups[2] = element("Renfield (old) 12:02", ROW)
    group = element("Renfield (old) ok")
    group.fields = [element("Renfield (old)"), element("ok", text="ok")]
    chat.groups.append(group)
    with pytest.raises(RuntimeError):
        chat.reply(chat, PROMPT, "Renfield")
    assert chat.reply(chat, PROMPT, "Renfield (old)").body == "ok"
    group.fields[0] = element("Renfield")
    assert chat.reply(chat, PROMPT, "Renfield (old)") is None
