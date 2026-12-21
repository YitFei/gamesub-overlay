# Subtitles hidden behind larp-more-better 0.8 borderless (2026-12-22)

## Symptom

GTA VI through larp-more-better (lmb) 0.8.1 with `window_mode = "borderless"`: the overlay keeps
recognising audio but nothing is visible. Pressing the Win key makes the subtitles appear. Windowed
mode works.

## Cause (verified)

Two things together:

1. **lmb makes the game window topmost.** With `no_tearing = true` in `lmb.toml` (lmb sets
   `LARP_NO_TEARING=1`; `LARP_BORDERLESS_COMPOSED=1` does the same), lmb's borderless window is 1 px
   taller than the monitor and **HWND_TOPMOST while it is active**. lmb sets it topmost again on every
   `WM_ACTIVATE`/`WM_SETFOCUS` and drops it to `HWND_NOTOPMOST` when the game is deactivated. Source:
   `switch_borderless` and `apply_window_focus` in `crates/larp-gpu/src/host.rs`, tag v0.8.1 of
   github.com/larp-more-better/larp-more-better. This explains the Win key: the game loses focus, lmb
   drops topmost, and the overlay shows.
2. **`keep_on_top` never worked.** It called `ctypes.windll.user32.SetWindowPos` without argtypes,
   so `HWND_TOPMOST = -1` was passed as a 32-bit int. Every call failed with error 1400
   (`ERROR_INVALID_WINDOW_HANDLE`). The overlay was topmost only from Qt's
   `WindowStaysOnTopHint` when it was created. Any topmost window activated later, such as the lmb
   borderless game, stayed above it.

What it was **not**: independent flip / DWM skipping our layered window. A flip-model test window
covering the monitor runs in DXGI presentation mode `OVERLAY` (independent flip on an MPO plane)
whether or not the overlay is on top. Ordinary topmost windows over it stay visible, and removing
`WS_EX_LAYERED` changes nothing. Qt already draws the overlay through DirectComposition and sets
the layered attributes itself.

## Change

`overlay.py`: `SetWindowPos` gets a typed prototype, and `HWND_TOPMOST` is `wintypes.HWND(-1)`.
`keep_on_top` calls the new `raise_topmost(hwnd)`. The 250 ms timer in `app.py` now really puts
the overlay back above a game that made itself topmost. It never activates the overlay
(`SWP_NOACTIVATE`), and the game stays the foreground window. After each game activation the
subtitles can be hidden for at most 250 ms.

## Proof (without the game)

`scripts/flipmodel_test/flip_probe.py --composed` is a D3D11 FLIP_DISCARD window with vsync. Like
lmb 0.8.1 borderless with `no_tearing`, it is 1 px taller than the monitor and topmost on
activation. `overlay_demo.py --follow FlipProbe` runs the real `HudWindow` the way `app.py` does.
`capture.py` grabs the monitor through Desktop Duplication.

| | Before | After |
|---|---|---|
| Borderless (lmb `no_tearing`) | ![before](images/borderless-topmost-before.png) subtitle hidden, game above the overlay in the z-order | ![after](images/borderless-topmost-after.png) subtitle visible, overlay above the game, game still foreground |
| Windowed | visible | ![windowed](images/borderless-topmost-windowed.png) visible (cropped to the test window) |

`tests/test_overlay_topmost.py`: a topmost window created after the overlay must end up below it
after `raise_topmost`. It fails with the old untyped call (error 1400) and passes now.

Not tested: the real game with lmb, Streamline frame generation and DLSS. That needs the owner's run.
