"""Wrap a JPEG image into a single-slide PPTX (16:9, 1920×1080 px)."""
from __future__ import annotations

import io

from pptx import Presentation
from pptx.util import Emu


# 1920×1080 px at 96 dpi → EMU (1 px = 9144 EMU)
_W = Emu(1920 * 9144)
_H = Emu(1080 * 9144)


def jpeg_to_pptx(jpeg_bytes: bytes) -> bytes:
    prs = Presentation()
    prs.slide_width = _W
    prs.slide_height = _H

    blank_layout = prs.slide_layouts[6]   # completely blank layout
    slide = prs.slides.add_slide(blank_layout)

    img_stream = io.BytesIO(jpeg_bytes)
    slide.shapes.add_picture(img_stream, left=0, top=0, width=_W, height=_H)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
