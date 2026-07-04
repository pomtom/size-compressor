"""WebP handler: lossy re-encode at max effort; lossless sources stay
lossless when quality >= 90. Animated WebP is preserved frame-by-frame.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageSequence

from ..config import CompressionSettings
from .base import HandlerOutcome
from .image_common import (
    ImageHandlerBase,
    metadata_kwargs,
    solve_target_size,
    to_buffer,
)


def _is_lossless_webp(path: Path) -> bool:
    """Lossless WebP files carry a VP8L chunk in the RIFF header area."""
    with open(path, "rb") as fh:
        return b"VP8L" in fh.read(64)


class WebpHandler(ImageHandlerBase):
    format_name = "webp"

    def compress(
        self, src: Path, dst: Path, settings: CompressionSettings
    ) -> HandlerOutcome:
        img = Image.open(src)
        if getattr(img, "n_frames", 1) > 1:
            return self._compress_animated(img, src, dst, settings)
        img.close()
        self._src_lossless = _is_lossless_webp(src)
        return super().compress(src, dst, settings)

    def encode(
        self, img: Image.Image, quality: int, settings: CompressionSettings
    ) -> bytes:
        lossless = getattr(self, "_src_lossless", False) and quality >= 90
        return to_buffer(
            img,
            "WEBP",
            lossless=lossless,
            quality=quality,
            method=6,
            **metadata_kwargs(img, settings),
        )

    def _compress_animated(
        self, img: Image.Image, src: Path, dst: Path, settings: CompressionSettings
    ) -> HandlerOutcome:
        frames = [frame.copy() for frame in ImageSequence.Iterator(img)]
        durations = [frame.info.get("duration", 100) for frame in frames]
        loop = img.info.get("loop", 0)

        def encode(q: int) -> bytes:
            return to_buffer(
                frames[0],
                "WEBP",
                save_all=True,
                append_images=frames[1:],
                duration=durations,
                loop=loop,
                quality=q,
                method=4,  # method 6 is very slow across many frames
                **metadata_kwargs(img, settings),
            )

        target = settings.target_for(src.stat().st_size)
        if target is None:
            data, missed = encode(settings.effective_quality), False
        else:
            data, _, missed = solve_target_size(
                encode, target, settings.quality_floor
            )
        dst.write_bytes(data)
        return HandlerOutcome(
            target_missed=missed,
            message="target unreachable at quality floor" if missed else "",
        )
