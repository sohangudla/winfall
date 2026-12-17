"""Screen capture, resized to the size Claude reads images at so coordinates map back exactly."""
from __future__ import annotations

import base64
import io
import math
from dataclasses import dataclass

# High-resolution tier (Claude 4.7 and later).
MAX_EDGE, MAX_TOKENS = 2576, 4784


def resized_size(width: int, height: int, max_edge: int = MAX_EDGE, max_tokens: int = MAX_TOKENS):
    def fits(w, h):
        return (math.ceil(w / 28) * 28 <= max_edge and math.ceil(h / 28) * 28 <= max_edge
                and math.ceil(w / 28) * math.ceil(h / 28) <= max_tokens)
    if fits(width, height):
        return width, height
    if height > width:
        h, w = resized_size(height, width, max_edge, max_tokens)
        return w, h
    aspect = width / height
    lo, hi = 1, width
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if fits(mid, max(round(mid / aspect), 1)):
            lo = mid
        else:
            hi = mid
    return lo, max(round(lo / aspect), 1)


@dataclass
class Frame:
    png_b64: str
    width: int          # size of the image sent to the model
    height: int
    screen_w: int       # real screen size (logical pixels, as pyautogui uses)
    screen_h: int
    left: int = 0
    top: int = 0
    mime: str = "image/png"

    def to_screen(self, x: int, y: int) -> tuple[int, int]:
        x = min(max(x, 0), self.width - 1)
        y = min(max(y, 0), self.height - 1)
        return (self.left + round(x * self.screen_w / self.width),
                self.top + round(y * self.screen_h / self.height))


def capture(monitor: int = 1, max_width: int | None = None, fmt: str = "png") -> Frame:
    import mss
    from PIL import Image
    import pyautogui

    with (mss.MSS() if hasattr(mss, "MSS") else mss.mss()) as sct:
        mon = sct.monitors[monitor]
        shot = sct.grab(mon)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    # mss grabs physical pixels; pyautogui works in logical ones on scaled displays.
    log_w, log_h = pyautogui.size() if monitor == 1 else (mon["width"], mon["height"])
    w, h = resized_size(*img.size)
    if max_width and w > max_width:
        w, h = max_width, round(h * max_width / w)
    if (w, h) != img.size:
        img = img.resize((w, h), Image.BILINEAR)
    buf = io.BytesIO()
    if fmt == "jpeg":
        img.save(buf, format="JPEG", quality=70)
        mime = "image/jpeg"
    else:
        img.save(buf, format="PNG", compress_level=1)  # fast; size barely matters vs speed
        mime = "image/png"
    return Frame(base64.b64encode(buf.getvalue()).decode(), w, h, log_w, log_h,
                 0 if monitor == 1 else mon["left"], 0 if monitor == 1 else mon["top"], mime)
