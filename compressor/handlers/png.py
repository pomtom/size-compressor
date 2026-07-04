"""PNG handler.

Quality >= 90 stays strictly lossless (max deflate effort, ancillary chunks
dropped). Below 90 the quality knob maps to palette quantization — output is
still a valid PNG, just with a reduced colour count. Alpha survives via
RGBA-aware quantization (FASTOCTREE).
"""

from __future__ import annotations

from PIL import Image

from ..config import CompressionSettings
from .image_common import (
    ImageHandlerBase,
    metadata_kwargs,
    quantize_colors_for_quality,
    to_buffer,
)


class PngHandler(ImageHandlerBase):
    format_name = "png"

    def encode(
        self, img: Image.Image, quality: int, settings: CompressionSettings
    ) -> bytes:
        out = img
        if quality < 90 and img.mode != "P":
            colors = quantize_colors_for_quality(quality)
            source = img if img.mode in ("RGB", "RGBA", "L") else img.convert("RGBA")
            method = (
                Image.Quantize.FASTOCTREE
                if source.mode == "RGBA"
                else Image.Quantize.MEDIANCUT
            )
            out = source.quantize(colors=colors, method=method)

        return to_buffer(
            out,
            "PNG",
            optimize=True,
            compress_level=9,
            **metadata_kwargs(img, settings),
        )
