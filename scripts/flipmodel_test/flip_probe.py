"""Borderless full-screen flip-model test window that reports how Windows presents it.

A plain Win32 window that covers the primary monitor exactly (as larp-more-better's borderless
mode does) and presents a D3D11 FLIP_DISCARD swap chain with vsync every frame. Once per second
it prints the presentation mode DXGI reports for its last frame (IDXGISwapChainMedia):

    COMPOSED  DWM composes the desktop: other windows (the overlay) are drawn on top.
    OVERLAY   independent flip / direct scan-out: DWM shows the game's buffer as is and
              draws nothing over it, which is how the subtitles disappear.

Screenshots cannot show the difference (Desktop Duplication and Graphics Capture make DWM
compose), so this mode is the proof.

    uv run python scripts/flipmodel_test/flip_probe.py [seconds] [--windowed] [--composed]

--composed copies larp-more-better 0.8.1's borderless mode with LARP_NO_TEARING=1 (lmb.toml
no_tearing = true) or LARP_BORDERLESS_COMPOSED=1: the window is 1 px taller than the monitor and is
made HWND_TOPMOST whenever it is activated (HWND_NOTOPMOST when it is deactivated), see
switch_borderless / apply_window_focus in lmb's crates/larp-gpu/src/host.rs.
"""

import ctypes
import sys
import time
from ctypes import wintypes

user32 = ctypes.WinDLL('user32', use_last_error=True)
d3d11 = ctypes.WinDLL('d3d11')
kernel32 = ctypes.WinDLL('kernel32')

user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                wintypes.UINT]
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [('style', wintypes.UINT), ('lpfnWndProc', WNDPROC), ('cbClsExtra', ctypes.c_int),
                ('cbWndExtra', ctypes.c_int), ('hInstance', wintypes.HINSTANCE), ('hIcon', wintypes.HICON),
                ('hCursor', wintypes.HANDLE), ('hbrBackground', wintypes.HBRUSH),
                ('lpszMenuName', wintypes.LPCWSTR), ('lpszClassName', wintypes.LPCWSTR)]


class GUID(ctypes.Structure):
    _fields_ = [('a', ctypes.c_uint32), ('b', ctypes.c_uint16), ('c', ctypes.c_uint16), ('d', ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, s):
        import uuid
        u = uuid.UUID(s)
        return cls(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))


class DXGI_SWAP_CHAIN_DESC(ctypes.Structure):
    _fields_ = [('Width', wintypes.UINT), ('Height', wintypes.UINT), ('RefreshNum', wintypes.UINT),
                ('RefreshDen', wintypes.UINT), ('Format', wintypes.UINT), ('ScanlineOrdering', wintypes.UINT),
                ('Scaling', wintypes.UINT), ('SampleCount', wintypes.UINT), ('SampleQuality', wintypes.UINT),
                ('BufferUsage', wintypes.UINT), ('BufferCount', wintypes.UINT), ('OutputWindow', wintypes.HWND),
                ('Windowed', wintypes.BOOL), ('SwapEffect', wintypes.UINT), ('Flags', wintypes.UINT)]


class FRAME_STATISTICS_MEDIA(ctypes.Structure):
    _fields_ = [('PresentCount', wintypes.UINT), ('PresentRefreshCount', wintypes.UINT),
                ('SyncRefreshCount', wintypes.UINT), ('SyncQPCTime', ctypes.c_int64),
                ('SyncGPUTime', ctypes.c_int64), ('CompositionMode', ctypes.c_int),
                ('ApprovedPresentDuration', wintypes.UINT)]


MODES = {0: 'COMPOSED', 1: 'OVERLAY', 2: 'NONE', 3: 'COMPOSITION_FAILURE'}


def method(obj, index, restype, *argtypes):
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[index])


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    seconds = float(args[0]) if args else 20
    windowed = '--windowed' in sys.argv
    composed = '--composed' in sys.argv
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    w, h = (sw // 2, sh // 2) if windowed else (sw, sh + (1 if composed else 0))

    @WNDPROC
    def wndproc(hwnd, msg, wp, lp):
        if msg == 0x0002:  # WM_DESTROY
            user32.PostQuitMessage(0)
            return 0
        if composed and msg in (0x0006, 0x001C, 0x0007):  # WM_ACTIVATE, WM_ACTIVATEAPP, WM_SETFOCUS
            active = True if msg == 0x0007 else (wp & 0xFFFF) != 0
            user32.SetWindowPos(hwnd, wintypes.HWND(-1 if active else -2), 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x200)
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    hinst = kernel32.GetModuleHandleW(None)
    wc = WNDCLASSW(lpfnWndProc=wndproc, hInstance=hinst, lpszClassName='FlipProbe')
    user32.RegisterClassW(ctypes.byref(wc))
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    WS_POPUP, WS_VISIBLE = 0x80000000, 0x10000000
    hwnd = user32.CreateWindowExW(0, 'FlipProbe', 'FlipProbe', WS_POPUP | WS_VISIBLE,
                                  sw // 4 if windowed else 0, sh // 4 if windowed else 0, w, h,
                                  None, None, hinst, None)
    user32.SetForegroundWindow(hwnd)
    if composed:
        user32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, w, h, 0x200 | 0x20)

    desc = DXGI_SWAP_CHAIN_DESC(Width=w, Height=h, Format=87, SampleCount=1, BufferUsage=0x20,
                                BufferCount=2, OutputWindow=hwnd, Windowed=True, SwapEffect=4)  # FLIP_DISCARD
    swap, device, context = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    hr = d3d11.D3D11CreateDeviceAndSwapChain(None, 1, None, 0, None, 0, 7, ctypes.byref(desc),
                                             ctypes.byref(swap), ctypes.byref(device), None, ctypes.byref(context))
    if hr != 0:
        sys.exit(f'D3D11CreateDeviceAndSwapChain failed {hr & 0xffffffff:#x}')
    backbuf = ctypes.c_void_p()
    method(swap, 9, ctypes.c_long, wintypes.UINT, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
        swap, 0, ctypes.byref(GUID.parse('6f15aaf2-d208-4e89-9ab4-489535d34f9c')), ctypes.byref(backbuf))
    rtv = ctypes.c_void_p()
    method(device, 9, ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
        device, backbuf, None, ctypes.byref(rtv))
    media = ctypes.c_void_p()
    method(swap, 0, ctypes.c_long, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
        swap, ctypes.byref(GUID.parse('dd95b90b-f05f-4f6a-bd65-25bfb264bd84')), ctypes.byref(media))
    clear = method(context, 50, None, ctypes.c_void_p, ctypes.POINTER(ctypes.c_float * 4))
    omset = method(context, 33, None, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p)
    present = method(swap, 8, ctypes.c_long, wintypes.UINT, wintypes.UINT)
    stats = method(media, 3, ctypes.c_long, ctypes.POINTER(FRAME_STATISTICS_MEDIA))

    msg = wintypes.MSG()
    start = last = time.monotonic()
    frame = 0
    print(f'flip probe: {"windowed" if windowed else "borderless full screen"} {w}x{h}', flush=True)
    while time.monotonic() - start < seconds:
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        t = time.monotonic() - start
        color = (ctypes.c_float * 4)(0.1, 0.25 + 0.2 * ((t * 0.5) % 1), 0.35, 1.0)
        omset(context, 1, ctypes.byref(rtv), None)
        clear(context, rtv, ctypes.byref(color))
        present(swap, 1, 0)
        frame += 1
        if time.monotonic() - last >= 1:
            last = time.monotonic()
            s = FRAME_STATISTICS_MEDIA()
            hr = stats(media, ctypes.byref(s))
            mode = MODES.get(s.CompositionMode, s.CompositionMode) if hr == 0 else f'(no stats yet {hr & 0xffffffff:#x})'
            print(f'{t:5.1f}s frame {frame}: {mode}', flush=True)
    user32.DestroyWindow(hwnd)


if __name__ == '__main__':
    main()
