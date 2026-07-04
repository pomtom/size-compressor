"""GIF handler: palette reduction + Pillow frame-delta optimization.

Animation is fully preserved — per-frame durations, loop count, and
transparency-friendly disposal. The quality knob controls palette size.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageSequence

from ..config import CompressionSettings
from ..exceptions import CorruptFileError
from .base import BaseHandler, HandlerOutcome
from .image_common import quantize_colors_for_quality, solve_target_size, to_buffer


class GifHandler(BaseHandler):
    format_name = "gif"

    def compress(
        self, src: Path, dst: Path, settings: CompressionSettings
    ) -> HandlerOutcome:
        try:
            img = Image.open(src)
            frames = [frame.copy() for frame in ImageSequence.Iterator(img)]
        except Exception as exc:
            raise CorruptFileError(f"Cannot decode GIF: {exc}") from exc

        durations = [frame.info.get("duration", 100) for frame in frames]
        loop = img.info.get("loop", 0)
        animated = len(frames) > 1

        def encode(quality: int) -> bytes:
            colors = quantize_colors_for_quality(quality)
            quantized = [
                f.convert("RGBA").quantize(
                    colors=colors, method=Image.Quantize.FASTOCTREE
                )
                for f in frames
            ]
            kwargs: dict = {"optimize": True}
            if animated:
                kwargs.update(
                    save_all=True,
                    append_images=quantized[1:],
                    duration=durations,
                    loop=loop,
                    disposal=2,
                )
            return to_buffer(quantized[0], "GIF", **kwargs)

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
