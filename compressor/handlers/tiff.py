"""TIFF handler.

Strategy per page: photographic content (RGB/grayscale with many colours)
gets JPEG-in-TIFF at the requested quality; bilevel scans get Group 4 fax
compression; everything else (palette, alpha, few colours) gets lossless
LZW. Multi-page documents are preserved page-for-page.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageSequence

from ..config import CompressionSettings
from ..exceptions import CorruptFileError
from .base import BaseHandler, HandlerOutcome
from .image_common import metadata_kwargs, solve_target_size, to_buffer


def _is_photographic(img: Image.Image) -> bool:
    """More than 256 distinct colours in an RGB/L image reads as a photo."""
    if img.mode not in ("RGB", "L"):
        return False
    return img.getcolors(maxcolors=256) is None


class TiffHandler(BaseHandler):
    format_name = "tiff"

    def compress(
        self, src: Path, dst: Path, settings: CompressionSettings
    ) -> HandlerOutcome:
        try:
            img = Image.open(src)
            pages = [page.copy() for page in ImageSequence.Iterator(img)]
        except Exception as exc:
            raise CorruptFileError(f"Cannot decode TIFF: {exc}") from exc

        # One compression scheme for the whole file, chosen from page 1
        # (Pillow applies save kwargs to all appended pages).
        first = pages[0]
        if _is_photographic(first):
            compression = "jpeg"
        elif first.mode == "1":
            compression = "group4"
        else:
            compression = "tiff_lzw"

        def encode(quality: int) -> bytes:
            kwargs: dict = {"compression": compression}
            kwargs.update(metadata_kwargs(first, settings))
            if compression == "jpeg":
                kwargs["quality"] = quality
                # JPEG-in-TIFF cannot carry alpha or palettes
                normalized = [
                    p.convert("RGB") if p.mode not in ("RGB", "L") else p
                    for p in pages
                ]
            else:
                normalized = pages
            if len(normalized) > 1:
                kwargs.update(save_all=True, append_images=normalized[1:])
            return to_buffer(normalized[0], "TIFF", **kwargs)

        target = settings.target_for(src.stat().st_size)
        if target is None or compression != "jpeg":
            # lossless schemes have no quality knob to search over
            data = encode(settings.effective_quality)
            missed = target is not None and len(data) > target
        else:
            data, _, missed = solve_target_size(
                encode, target, settings.quality_floor
            )

        dst.write_bytes(data)
        return HandlerOutcome(
            target_missed=missed,
            message="target unreachable for this TIFF content" if missed else "",
        )
