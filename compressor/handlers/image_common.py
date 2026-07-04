"""Shared machinery for the Pillow-based image handlers.

The centrepiece is :func:`solve_target_size` — a binary search over the
quality knob (encoding to in-memory buffers) that powers both target-size
and reduce-by-percent modes for every format, including PDF embedded images.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Callable

from PIL import Image, ImageFile, ImageOps

from ..config import CompressionSettings
from ..exceptions import CorruptFileError
from ..handlers.base import BaseHandler, HandlerOutcome
from ..logging_setup import get_logger

log = get_logger("image")

# Be tolerant of slightly truncated files rather than crashing mid-batch.
ImageFile.LOAD_TRUNCATED_IMAGES = True

#: encode(quality) -> encoded bytes
EncodeFn = Callable[[int], bytes]

MAX_QUALITY = 95  # above this JPEG-style encoders balloon in size for no visible gain
MIN_DOWNSCALE_EDGE = 640
DOWNSCALE_STEP = 0.85
TARGET_TOLERANCE = 0.05  # stop once within 5% under the target


def open_image(path: Path) -> Image.Image:
    """Open an image, normalising EXIF orientation into the pixel data."""
    try:
        img = Image.open(path)
        img.load()
    except Exception as exc:
        raise CorruptFileError(f"Cannot decode image: {exc}") from exc
    return ImageOps.exif_transpose(img)


def metadata_kwargs(img: Image.Image, settings: CompressionSettings) -> dict:
    """Save kwargs implementing the metadata policy.

    ICC profiles are always preserved (colour correctness); EXIF only with
    ``keep_metadata``. Orientation is already applied by :func:`open_image`,
    so stripping EXIF never rotates the image.
    """
    kwargs: dict = {}
    icc = img.info.get("icc_profile")
    if icc:
        kwargs["icc_profile"] = icc
    if settings.keep_metadata and img.info.get("exif"):
        kwargs["exif"] = img.info["exif"]
    return kwargs


def solve_target_size(
    encode: EncodeFn,
    target: int,
    quality_floor: int,
    quality_ceiling: int = MAX_QUALITY,
) -> tuple[bytes, int, bool]:
    """Find the highest quality whose output fits ``target`` bytes.

    Returns ``(data, quality_used, target_missed)``. If even the floor
    quality overshoots the target, the floor result is returned with
    ``target_missed=True`` (best-effort policy).
    """
    data = encode(quality_ceiling)
    if len(data) <= target:
        return data, quality_ceiling, False

    floor_data = encode(quality_floor)
    if len(floor_data) > target:
        return floor_data, quality_floor, True

    best, best_q = floor_data, quality_floor
    lo, hi = quality_floor, quality_ceiling
    while hi - lo > 2:
        mid = (lo + hi) // 2
        data = encode(mid)
        if len(data) <= target:
            best, best_q, lo = data, mid, mid
            if len(data) >= target * (1 - TARGET_TOLERANCE):
                break  # close enough under the target
        else:
            hi = mid
    return best, best_q, False


def solve_with_downscale(
    encode_at_scale: Callable[[float, int], bytes],
    target: int,
    quality_floor: int,
) -> tuple[bytes, bool]:
    """Aggressive mode: shrink resolution until the target fits.

    Runs the quality search at scale 1.0 first; on a miss, reduces the scale
    by ``DOWNSCALE_STEP`` per iteration (never below ``MIN_DOWNSCALE_EDGE``
    on the long side — the caller's encode function enforces that by
    clamping) and retries at the floor quality.
    """
    data, _, missed = solve_target_size(
        lambda q: encode_at_scale(1.0, q), target, quality_floor
    )
    if not missed:
        return data, False

    scale = DOWNSCALE_STEP
    for _ in range(12):
        candidate = encode_at_scale(scale, quality_floor)
        if len(candidate) <= target:
            # dimensions now fit at floor quality; walk quality back up
            data, _, missed = solve_target_size(
                lambda q, s=scale: encode_at_scale(s, q), target, quality_floor
            )
            return data, missed
        if len(candidate) >= len(data):
            break  # scaling has stopped helping (hit the minimum edge clamp)
        data = candidate
        scale *= DOWNSCALE_STEP
    return data, True


def scaled_copy(img: Image.Image, scale: float) -> Image.Image:
    """Return ``img`` resized by ``scale`` (clamped to a sane minimum edge)."""
    if scale >= 1.0:
        return img
    w, h = img.size
    factor = max(scale, MIN_DOWNSCALE_EDGE / max(w, h, 1))
    if factor >= 1.0:
        return img
    return img.resize(
        (max(1, round(w * factor)), max(1, round(h * factor))),
        Image.Resampling.LANCZOS,
    )


class ImageHandlerBase(BaseHandler):
    """Template for single-image handlers.

    Subclasses implement :meth:`encode` (image + quality -> bytes) and the
    base class wires up all three compression modes plus optional
    downscaling. Multi-frame formats (GIF, TIFF) override :meth:`compress`
    directly instead.
    """

    def encode(
        self, img: Image.Image, quality: int, settings: CompressionSettings
    ) -> bytes:
        raise NotImplementedError

    def compress(
        self, src: Path, dst: Path, settings: CompressionSettings
    ) -> HandlerOutcome:
        img = open_image(src)
        target = settings.target_for(src.stat().st_size)

        if target is None:
            data = self.encode(img, settings.effective_quality, settings)
            missed = False
        elif settings.allow_downscale:
            data, missed = solve_with_downscale(
                lambda scale, q: self.encode(scaled_copy(img, scale), q, settings),
                target,
                settings.quality_floor,
            )
        else:
            data, _, missed = solve_target_size(
                lambda q: self.encode(img, q, settings),
                target,
                settings.quality_floor,
            )

        dst.write_bytes(data)
        message = "target unreachable at quality floor" if missed else ""
        return HandlerOutcome(target_missed=missed, message=message)


def to_buffer(img: Image.Image, format: str, **save_kwargs) -> bytes:
    """Encode ``img`` into memory and return the bytes."""
    buf = io.BytesIO()
    img.save(buf, format=format, **save_kwargs)
    return buf.getvalue()


def quantize_colors_for_quality(quality: int) -> int:
    """Map quality 1-89 to a palette size (256 down to 16 colours)."""
    quality = max(1, min(quality, 89))
    return max(16, int(16 + (256 - 16) * (quality / 89)))
