"""Grab what the monitor actually shows (DXGI Desktop Duplication) and save a half-size PNG.

    uv run --with dxcam --with pillow python scripts/flipmodel_test/capture.py out.png
"""

import sys
import time

import dxcam
from PIL import Image


def main():
    out = sys.argv[1]
    cam = dxcam.create(output_color='BGRA')
    frame = None
    for _ in range(50):
        frame = cam.grab()
        if frame is not None:
            break
        time.sleep(0.05)
    if frame is None:
        sys.exit('no frame')
    img = Image.fromarray(frame[:, :, [2, 1, 0]])
    img.resize((img.width // 2, img.height // 2)).save(out)
    print('saved', out, img.size)


if __name__ == '__main__':
    main()
