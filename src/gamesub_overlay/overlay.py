"""Transparent, always-on-top, click-through window that hosts upstream Hud.qml."""

import ctypes
import os
from ctypes import wintypes
import sys

from PySide6.QtCore import QRect, QUrl, Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtQuick import QQuickView

from . import paths

user32 = ctypes.windll.user32 if sys.platform == 'win32' else None
HWND_TOPMOST = wintypes.HWND(-1)
SWP_NOMOVE, SWP_NOSIZE, SWP_NOACTIVATE = 0x2, 0x1, 0x10
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TRANSPARENT, WS_EX_LAYERED = 0x80, 0x08000000, 0x20, 0x80000

if user32 is not None:
    # Typed, so HWND_TOPMOST reaches Windows as a 64-bit -1. Untyped, ctypes passes -1 as a 32-bit
    # int, SetWindowPos fails with ERROR_INVALID_WINDOW_HANDLE and the overlay is never re-raised:
    # a game that makes itself topmost when it is activated (larp-more-better borderless with
    # no_tearing) then stays above the subtitles until it loses focus.
    _SetWindowPos = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, wintypes.UINT,
                                       use_last_error=True)(('SetWindowPos', user32))

    def raise_topmost(hwnd: int) -> bool:
        """Put hwnd on top of the topmost windows (above a game that made itself topmost), without
        activating it."""
        return bool(_SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE))
else:  # pragma: no cover
    def raise_topmost(hwnd: int) -> bool:
        return False


class HudWindow(QQuickView):
    def __init__(self, translator=None, style=None):
        super().__init__()
        self.setFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                      | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput
                      | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        self.setColor(QColor(0, 0, 0, 0))
        self.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        self.setTitle('GameSub Overlay')
        self.warnings = []
        self.engine().warnings.connect(lambda ms: self.warnings.extend(m.toString() for m in ms))
        self._styled = False
        self.hud = None
        self.patch_problem = ''
        self.style = style
        self.load(translator)

    def load(self, translator=None):
        """(Re)load the HUD: the patched copy (labels via gsTr, caption style via gsStyle), or the
        original upstream QML if it cannot be patched."""
        from .hud_i18n import HudTranslator
        from .hud_patch import patched_hud
        from .hud_style import CaptionStyle
        if translator is None:
            translator = HudTranslator('zh-Hans')       # no translation: labels stay as they are
        if self.style is None:
            self.style = CaptionStyle()
        qml = paths.HUD_QML
        patched, self.patch_problem = patched_hud()
        if patched is not None:
            qml = patched
        self.translator = translator
        self.rootContext().setContextProperty('gsTr', translator)
        self.rootContext().setContextProperty('gsStyle', self.style)
        self.warnings.clear()
        self.setSource(QUrl())
        self.engine().clearComponentCache()
        self.setSource(QUrl.fromLocalFile(str(qml)))
        hud = self.rootObject()
        if hud is None or hud.property('hudApiVersion') != 1:
            if qml != paths.HUD_QML:       # never lose the overlay because of our patch
                self.patch_problem = 'patched HUD failed to load: ' + '; '.join(self.warnings[-3:])
                self.setSource(QUrl())
                self.engine().clearComponentCache()
                self.setSource(QUrl.fromLocalFile(str(paths.HUD_QML)))
                hud = self.rootObject()
            if hud is None or hud.property('hudApiVersion') != 1:
                raise RuntimeError('无法加载 HUD（upstream/hud/Hud.qml）：' + '; '.join(self.warnings[-3:]))
        self.hud = hud
        self.patched = qml != paths.HUD_QML

    def set_state(self, state: dict):
        self.hud.setProperty('hudState', state)

    @property
    def has_content(self) -> bool:
        return bool(self.hud.property('hasContent'))

    def place(self, rect: QRect):
        if rect.isValid() and self.geometry() != rect:
            self.setGeometry(rect)

    def show_overlay(self):
        self.show()
        self._apply_native_style()
        self.keep_on_top()

    def _apply_native_style(self):
        if user32 is None or self._styled:
            return
        hwnd = int(self.winId())
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE,
                              style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_LAYERED)
        self._styled = True

    def keep_on_top(self):
        if user32 is not None and self.isVisible():
            raise_topmost(int(self.winId()))


# -- target window tracking (Win32) --------------------------------------------------
if user32 is not None:
    kernel32 = ctypes.windll.kernel32
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

    def _process_name(pid: int) -> str:
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ''
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(len(buf))
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return buf.value.rsplit('\\', 1)[-1]
            return ''
        finally:
            kernel32.CloseHandle(handle)

    def top_level_windows():
        """Visible, titled, non-minimized top-level windows as (hwnd, process name, title)."""
        result = []
        own_pid = os.getpid()

        def callback(hwnd, _):
            if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):  # GW_OWNER
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if not length:
                return True
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title, length + 1)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == own_pid:  # never follow our own overlay
                return True
            result.append((hwnd, _process_name(pid.value), title.value))
            return True

        user32.EnumWindows(WNDENUMPROC(callback), 0)
        return result

    def find_window(patterns):
        """Largest visible window of a process whose exe name matches one of the patterns.

        Minimized windows are returned only when no other match exists (callers hide the
        overlay while the game is minimized instead of falling back to the whole monitor).
        """
        import fnmatch
        if isinstance(patterns, str):
            patterns = [patterns]
        patterns = [p.lower() for p in patterns if p]
        best, best_area, minimized = None, 0, None
        for hwnd, name, _ in top_level_windows():
            name = name.lower()
            if not any(fnmatch.fnmatchcase(name, p) for p in patterns):
                continue
            if user32.IsIconic(hwnd):
                minimized = minimized or hwnd
                continue
            rect = client_rect(hwnd)
            area = rect.width() * rect.height() if rect else 0
            if area > best_area:
                best, best_area = hwnd, area
        return best or minimized

    def is_minimized(hwnd) -> bool:
        return bool(user32.IsIconic(hwnd))

    def client_rect(hwnd) -> QRect | None:
        """Client area in physical screen pixels."""
        if not user32.IsWindow(hwnd) or user32.IsIconic(hwnd):
            return None
        rect = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(rect))
        origin = wintypes.POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(origin))
        if rect.right <= 0 or rect.bottom <= 0:
            return None
        return QRect(origin.x, origin.y, rect.right, rect.bottom)
else:  # pragma: no cover
    def top_level_windows():
        return []

    def find_window(patterns):
        return None

    def is_minimized(hwnd):
        return False

    def client_rect(hwnd):
        return None


def physical_to_logical(rect: QRect) -> QRect:
    """Map a physical-pixel rectangle to Qt's device-independent coordinates."""
    for screen in QGuiApplication.screens():
        dpr = screen.devicePixelRatio()
        geo = screen.geometry()
        phys = QRect(geo.x(), geo.y(), round(geo.width() * dpr), round(geo.height() * dpr))
        if phys.contains(rect.center()):
            return QRect(geo.x() + round((rect.x() - geo.x()) / dpr), geo.y() + round((rect.y() - geo.y()) / dpr),
                         round(rect.width() / dpr), round(rect.height() / dpr))
    return rect


def fit_aspect(rect: QRect, ratio: float = 16 / 9) -> QRect:
    """Largest centred rectangle of the given aspect ratio inside rect (the game picture)."""
    if rect.width() <= 0 or rect.height() <= 0:
        return rect
    if rect.width() / rect.height() > ratio:
        w = round(rect.height() * ratio)
        return QRect(rect.x() + (rect.width() - w) // 2, rect.y(), w, rect.height())
    h = round(rect.width() / ratio)
    return QRect(rect.x(), rect.y() + (rect.height() - h) // 2, rect.width(), h)


def monitor_rect(index: int) -> QRect:
    screens = QGuiApplication.screens()
    screen = screens[index] if 0 <= index < len(screens) else QGuiApplication.primaryScreen()
    return screen.geometry()
