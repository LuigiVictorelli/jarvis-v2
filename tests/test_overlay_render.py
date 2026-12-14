import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Win32 memory bitmaps", allow_module_level=True)

import win32gui

from probes.grok.overlay import render

WORK = (-1920, 40, 0, 1080)


def ink(body: str):
    with render(body, WORK, 96) as (dc, _, (width, height)):
        background = win32gui.GetPixel(dc, 0, 0)
        return {
            (x, y)
            for y in range(height)
            for x in range(width)
            if win32gui.GetPixel(dc, x, y) != background
        }


def test_literal_text_and_blank_lines():
    first = "Olá & café — 😀"
    full = ink(first + "\r\n\r\nÚltima!")
    assert full == ink(first + "\n\nÚltima!")
    assert max(y for _, y in full) > max(y for _, y in ink(first + "\nÚltima!"))
    assert full - ink(first + "\n\nÚltima")
    assert ink("A&B") - ink("AB")


@pytest.mark.parametrize("dpi", [96, 120, 192])
def test_wrapping_and_placement(dpi):
    with render("W", WORK, dpi) as (_, (x, y), (width, height)):
        assert WORK[0] < x < x + width < WORK[2]
        assert WORK[2] - x - width == y - WORK[1] == dpi // 4
        assert width == 5 * dpi
    with render("W" * 120, WORK, dpi) as (_, _, (_, wrapped)):
        assert height < wrapped <= WORK[3] - y


@pytest.mark.parametrize("body", ["first\0last", "line\n" * 100, "a" * 65535])
def test_rejects_truncation(body):
    with pytest.raises(ValueError), render(body, WORK, 96):
        pytest.fail("Incomplete reply accepted")
