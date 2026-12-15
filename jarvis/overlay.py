import ctypes as ct
from ctypes import wintypes as w
from pathlib import Path

from .voice import Update


class Frost:
    def __init__(self, work, dpi):
        self.dll = dll = ct.OleDLL(str(Path(__file__).parent / "frost" / "Frost.dll"))
        dll.FrostOpen.argtypes = [ct.POINTER(w.RECT), w.UINT, ct.POINTER(w.HWND)]
        dll.FrostPlace.argtypes = [ct.POINTER(w.RECT), w.UINT]
        dll.FrostUpdate.argtypes = [ct.c_int, w.LPCWSTR, w.LPCWSTR]
        dll.FrostClose.argtypes = []
        dll.FrostClose.restype = None
        hwnd = w.HWND()
        dll.FrostOpen(ct.byref(w.RECT(*work)), dpi, ct.byref(hwnd))
        self.hwnd = hwnd.value

    def place(self, work, dpi):
        self.dll.FrostPlace(ct.byref(w.RECT(*work)), dpi)

    def update(self, update: Update):
        if update.reply is not None and "\0" in update.reply:
            raise ValueError("Reply contains an embedded null")
        self.dll.FrostUpdate(update.phase, update.label, update.reply)

    def close(self):
        self.dll.FrostClose()
