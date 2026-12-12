"""Screenshot the active window and detect when it has changed."""
from __future__ import annotations

import base64
import io

import mss
from PIL import Image, ImageChops, ImageStat


class ScreenCapturer:
    def __init__(self) -> None:
        self._sct = mss.mss()

    def grab(self, rect: tuple[int, int, int, int] | None) -> Image.Image:
        """Capture `rect` (left, top, width, height), clipped to the screens.

        Falls back to the primary monitor when the rect is unknown.
        """
        virtual = self._sct.monitors[0]   # bounding box of all monitors
        if rect is None:
            region = self._sct.monitors[1]
        else:
            left, top, width, height = rect
            right, bottom = left + width, top + height
            v_right = virtual["left"] + virtual["width"]
            v_bottom = virtual["top"] + virtual["height"]
            left, top = max(left, virtual["left"]), max(top, virtual["top"])
            right, bottom = min(right, v_right), min(bottom, v_bottom)
            if right - left < 50 or bottom - top < 50:
                region = self._sct.monitors[1]
            else:
                region = {"left": left, "top": top, "width": right - left, "height": bottom - top}
        shot = self._sct.grab(region)
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def thumbnail(img: Image.Image) -> Image.Image:
    """Tiny greyscale version used only for change detection."""
    return img.convert("L").resize((64, 40))


def difference(a: Image.Image | None, b: Image.Image) -> float:
    if a is None or a.size != b.size:
        return 255.0
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


def to_data_url(img: Image.Image, max_side: int) -> str:
    img = img.copy()
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
