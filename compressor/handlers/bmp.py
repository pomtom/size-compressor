"""BMP handler — with honest expectations.

BMP is an uncompressed format, so in-format savings come only from bit-depth
reduction (24/32bpp -> 8bpp palette when quality < 90). The engine's
``--convert-fallback`` path offers BMP -> PNG when that isn't enough; by
default we never change the extension.
"""

from __future__ import annotations

from PIL import Image

from ..config import CompressionSettings
from .image_common import ImageHandlerBase, quantize_colors_for_quality, to_buffer


class BmpHandler(ImageHandlerBase):
    format_name = "bmp"

    def encode(
        self, img: Image.Image, quality: int, settings: CompressionSettings
    ) -> bytes:
        out = img
        if img.mode == "RGBA":
            out = img.convert("RGB")  # BMP alpha support is unreliable; drop padding byte
        if quality < 90 and out.mode != "P":
            out = out.convert("RGB").quantize(
                colors=quantize_colors_for_quality(quality),
                method=Image.Quantize.MEDIANCUT,
            )
        return to_buffer(out, "BMP")
