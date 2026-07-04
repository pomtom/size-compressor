"""Compression settings model and size-string parsing.

The three user-facing modes (quality / target size / reduce-by-percent) are
mutually exclusive. ``reduce_percent`` is resolved per-file into a byte
target via :meth:`CompressionSettings.target_for`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

DEFAULT_QUALITY = 80
DEFAULT_QUALITY_FLOOR = 20

_SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(B|KB|MB|GB)?\s*$", re.IGNORECASE)
_SIZE_UNITS = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3}


def parse_size(text: str) -> int:
    """Parse a human size string like ``"500KB"`` or ``"2.5 MB"`` into bytes.

    Raises ``ValueError`` for anything unparseable or non-positive.
    """
    match = _SIZE_RE.match(text)
    if not match:
        raise ValueError(f"Invalid size: {text!r} (expected e.g. '500KB', '2MB')")
    value = float(match.group(1)) * _SIZE_UNITS[(match.group(2) or "B").upper()]
    size = int(value)
    if size <= 0:
        raise ValueError(f"Size must be positive: {text!r}")
    return size


def parse_percent(text: str) -> float:
    """Parse ``"40"`` or ``"40%"`` into 40.0; must be in (0, 100)."""
    value = float(text.rstrip("% \t"))
    if not 0 < value < 100:
        raise ValueError(f"Reduction percent must be between 0 and 100: {text!r}")
    return value


@dataclass(frozen=True)
class CompressionSettings:
    """Immutable bundle of options controlling one compression run.

    Exactly one of ``quality`` / ``target_size_bytes`` / ``reduce_percent``
    should be set; :func:`make_settings` enforces this and applies the
    default quality when none is given.
    """

    quality: int | None = None
    target_size_bytes: int | None = None
    reduce_percent: float | None = None
    keep_metadata: bool = False
    allow_downscale: bool = False
    convert_fallback: bool = False
    overwrite: bool = False
    copy_skipped: bool = True
    quality_floor: int = DEFAULT_QUALITY_FLOOR

    def target_for(self, original_size: int) -> int | None:
        """Resolve the byte target for a file of ``original_size``, if any."""
        if self.target_size_bytes is not None:
            return self.target_size_bytes
        if self.reduce_percent is not None:
            return max(1, int(original_size * (1 - self.reduce_percent / 100)))
        return None

    @property
    def effective_quality(self) -> int:
        """Quality to use in plain quality mode."""
        return self.quality if self.quality is not None else DEFAULT_QUALITY


def make_settings(**kwargs) -> CompressionSettings:
    """Validate and build a :class:`CompressionSettings`.

    Enforces mode exclusivity and value ranges so downstream code can trust
    the object without re-checking.
    """
    modes = [
        kwargs.get("quality"),
        kwargs.get("target_size_bytes"),
        kwargs.get("reduce_percent"),
    ]
    set_modes = sum(m is not None for m in modes)
    if set_modes > 1:
        raise ValueError(
            "Choose only one of: quality, target size, or reduction percent."
        )
    quality = kwargs.get("quality")
    if quality is not None and not 1 <= quality <= 100:
        raise ValueError(f"Quality must be 1-100, got {quality}")
    floor = kwargs.get("quality_floor", DEFAULT_QUALITY_FLOOR)
    if not 1 <= floor <= 100:
        raise ValueError(f"Quality floor must be 1-100, got {floor}")
    return CompressionSettings(**kwargs)
