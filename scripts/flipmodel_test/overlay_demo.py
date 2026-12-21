"""Show the real HudWindow with a sample subtitle and, every 250 ms, place it over the target
window and call keep_on_top, as app.py's _update_geometry does while following a game.

    uv run python scripts/flipmodel_test/overlay_demo.py [seconds] [--follow WINDOW_TITLE]

Without --follow the overlay covers the primary monitor.
"""

import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication

from gamesub_overlay import overlay
from gamesub_overlay.demo import sample_state


def main():
    args = sys.argv[1:]
    follow = args[args.index('--follow') + 1] if '--follow' in args else None
    seconds = float(args[0]) if args and not args[0].startswith('--') else 20
    app = QGuiApplication(sys.argv)
    win = overlay.HudWindow()

    def update():
        rect = None
        if follow:
            hwnd = overlay.user32.FindWindowW(None, follow)
            phys = overlay.client_rect(hwnd) if hwnd else None
            if phys is not None:
                rect = overlay.physical_to_logical(phys)
        win.place(rect or overlay.monitor_rect(0))
        if not win.isVisible():
            win.show_overlay()
        win.keep_on_top()

    update()
    win.set_state(sample_state('npc'))
    QTimer(interval=250, timeout=update, parent=app).start()
    QTimer.singleShot(int(seconds * 1000), app.quit)
    app.exec()


if __name__ == '__main__':
    main()
