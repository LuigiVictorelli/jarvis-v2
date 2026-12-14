import ctypes as ct
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from ctypes import wintypes as w

import win32con as c
import win32gui as gui

_gdi = ct.WinDLL("gdi32", use_last_error=True)
_user = ct.WinDLL("user32", use_last_error=True)
_gdi.CreateFontW.restype = w.HFONT
_gdi.CreateBitmap.restype = w.HBITMAP
_gdi.CreateSolidBrush.restype = w.HBRUSH

Work = tuple[int, int, int, int]
_FLAGS = c.DT_NOPREFIX | c.DT_WORDBREAK | c.DT_EDITCONTROL | c.DT_EXPANDTABS


class ReplyTooLong(ValueError):
    pass


@contextmanager
def render(body: str, work: Work, dpi: int, *, bot="Grok Bot", bottom_right=False):
    header = f"JARVIS   /   {bot}"
    if dpi <= 0 or not body.strip() or "\0" in body:
        raise ValueError("Expected positive DPI and nonempty text without NUL")
    body = body.replace("\r\n", "\n").replace("\r", "\n")
    if body.endswith("\n"):
        body += " "
    if len(body.encode("utf-16-le")) // 2 > 32767:
        raise ReplyTooLong("Reply exceeds the GDI text length limit")

    def px(value: int) -> int:
        return round(value * dpi / 96)

    left, top, right, bottom = work
    margin, pad = px(24), px(20)
    width = min(px(480), right - left - 2 * margin)
    text_width = width - 2 * pad
    with ExitStack() as resources:
        dc = gui.CreateCompatibleDC(0)
        resources.callback(gui.DeleteDC, dc)

        def own(handle: int) -> int:
            if not handle:
                raise ct.WinError(ct.get_last_error())
            resources.callback(gui.DeleteObject, handle)
            return handle

        def select(handle: int):
            previous = gui.SelectObject(dc, handle)
            resources.callback(gui.SelectObject, dc, previous)

        def font(size: int, weight: int):
            handle = own(
                _gdi.CreateFontW(
                    -px(size),
                    0,
                    0,
                    0,
                    weight,
                    0,
                    0,
                    0,
                    c.DEFAULT_CHARSET,
                    0,
                    0,
                    c.ANTIALIASED_QUALITY,
                    0,
                    "Segoe UI",
                )
            )
            select(handle)
            return handle

        def draw(text: str, rect: w.RECT, flags: int) -> int:
            height = _user.DrawTextW(w.HDC(dc), text, -1, ct.byref(rect), flags)
            if not height:
                raise RuntimeError("Unable to draw reply text")
            return height

        title_font = font(14, 600)
        title_width, title_height = gui.GetTextExtentPoint32(dc, header)
        if title_width > text_width:
            raise ValueError("Work area too narrow for reply card")
        font(18, 400)
        y = pad + title_height + px(10)
        bounds = w.RECT(0, 0, text_width, 0)
        height = draw(body, bounds, _FLAGS | c.DT_CALCRECT)
        card_height = y + height + pad
        if bounds.right > text_width or card_height + 2 * margin > bottom - top:
            raise ReplyTooLong("Full reply does not fit in the work area")

        select(own(_gdi.CreateBitmap(width, card_height, 1, 32, None)))
        background = own(_gdi.CreateSolidBrush(0x282019))
        area = w.RECT(0, 0, width, card_height)
        if not _user.FillRect(w.HDC(dc), ct.byref(area), w.HBRUSH(background)):
            raise RuntimeError("Unable to paint reply background")
        gui.SetBkMode(dc, c.TRANSPARENT)
        gui.SetTextColor(dc, 0xFFF8F4)
        painted = draw(body, w.RECT(pad, y, width - pad, y + height), _FLAGS)
        if painted != height:
            raise RuntimeError("Painted reply height differs from its measured height")
        gui.SelectObject(dc, title_font)
        gui.SetTextColor(dc, 0xDDE574)
        draw(header, w.RECT(pad, pad, width - pad, y), c.DT_SINGLELINE)
        y = bottom - margin - card_height if bottom_right else top + margin
        yield dc, (right - margin - width, y), (width, card_height)


@contextmanager
def overlay(
    body: str, work: Work, dpi: int, *, bot="Grok Bot", bottom_right=False
) -> Iterator[int]:
    """Yield a click-through HWND while the caller pumps messages on this thread."""
    style = (
        c.WS_EX_LAYERED
        | c.WS_EX_TRANSPARENT
        | c.WS_EX_NOACTIVATE
        | c.WS_EX_TOOLWINDOW
        | c.WS_EX_TOPMOST
    )
    with ExitStack() as lifetime:
        with render(body, work, dpi, bot=bot, bottom_right=bottom_right) as (
            dc,
            position,
            size,
        ):
            hwnd = gui.CreateWindowEx(
                style,
                "STATIC",
                "",
                c.WS_POPUP | c.WS_DISABLED,
                *position,
                *size,
                0,
                0,
                0,
                None,
            )
            lifetime.callback(gui.DestroyWindow, hwnd)
            gui.UpdateLayeredWindow(
                hwnd, 0, position, size, dc, (0, 0), 0, (0, 0, 255, 0), c.ULW_OPAQUE
            )
        gui.SetWindowPos(
            hwnd,
            c.HWND_TOPMOST,
            0,
            0,
            0,
            0,
            c.SWP_NOACTIVATE | c.SWP_SHOWWINDOW | c.SWP_NOMOVE | c.SWP_NOSIZE,
        )
        yield hwnd
