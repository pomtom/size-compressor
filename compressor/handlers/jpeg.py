"""JPEG handler: quality re-encode with progressive + optimized Huffman."""

from __future__ import annotations

from PIL import Image

from ..config import CompressionSettings
from .image_common import ImageHandlerBase, metadata_kwargs, to_buffer


class JpegHandler(ImageHandlerBase):
    format_name = "jpeg"

    def encode(
        self, img: Image.Image, quality: int, settings: CompressionSettings
    ) -> bytes:
        if img.mode in ("RGBA", "LA", "P", "PA"):
            # JPEG has no alpha channel: composite on white
            rgba = img.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.getchannel("A"))
            img = background
        elif img.mode not in ("RGB", "L", "CMYK"):
            img = img.convert("RGB")

        return to_buffer(
            img,
            "JPEG",
            quality=quality,
            optimize=True,
            progressive=True,
            # full chroma at high quality, 4:2:0 below where it's imperceptible
            subsampling=0 if quality >= 75 else 2,
            **metadata_kwargs(img, settings),
        )
