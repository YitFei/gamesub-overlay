"""The overlay must get back above a game window that made itself topmost after the overlay was
shown (larp-more-better 0.8 borderless with no_tearing does this on every activation)."""

import ctypes
import sys
from ctypes import wintypes

import pytest

pytestmark = pytest.mark.skipif(sys.platform != 'win32', reason='Win32 z-order')

from gamesub_overlay import overlay  # noqa: E402

if sys.platform == 'win32':
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.GetTopWindow.restype = wintypes.HWND
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.DestroyWindow.argtypes = [wintypes.HWND]

WS_POPUP, WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000000, 0x8, 0x80, 0x08000000


def _topmost_window():
    """A hidden topmost window (hidden windows keep their z-order, nothing appears on screen)."""
    hwnd = user32.CreateWindowExW(WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, 'STATIC', 'gs-test',
                                  WS_POPUP, 0, 0, 10, 10, None, None, None, None)
    assert hwnd, ctypes.get_last_error()
    return hwnd


def _above(a, b) -> bool:
    h = user32.GetTopWindow(None)
    while h:
        if h == a:
            return True
        if h == b:
            return False
        h = user32.GetWindow(h, 2)  # GW_HWNDNEXT
    raise AssertionError('windows not found in the z-order')


def test_raise_topmost_goes_above_a_later_topmost_window():
    hud = _topmost_window()
    game = _topmost_window()          # made topmost after the overlay: above it
    try:
        assert _above(game, hud)
        assert overlay.raise_topmost(hud), ctypes.get_last_error()
        assert _above(hud, game)
    finally:
        user32.DestroyWindow(game)
        user32.DestroyWindow(hud)
