"""CompressionEngine: detect -> dispatch -> compare -> atomic write.

The engine owns everything handlers shouldn't have to think about:
temp-file atomicity, the never-worse guarantee (output larger than input ->
copy the original instead), the optional BMP/TIFF -> PNG conversion
fallback, and mapping exceptions to per-file results.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from .config import CompressionSettings
from .detection import detect_format
from .exceptions import (
    CompressionError,
    CorruptFileError,
    EncryptedPdfError,
)
from .handlers import get_handler
from .logging_setup import get_logger
from .results import CompressionResult, Status

log = get_logger("engine")

#: Formats eligible for the --convert-fallback PNG escape hatch.
CONVERTIBLE_TO_PNG = {"bmp", "tiff"}


class CompressionEngine:
    """Compress one file at a time; stateless and safe to use per-process."""

    def compress_file(
        self, src: Path, dst: Path, settings: CompressionSettings
    ) -> CompressionResult:
        src, dst = Path(src), Path(dst)
        original_size = src.stat().st_size

        fmt = detect_format(src)
        if fmt is None:
            return CompressionResult(
                src, None, original_size, None,
                Status.SKIPPED_UNSUPPORTED, "unsupported file type",
            )
        handler = get_handler(fmt)
        if handler is None:
            return CompressionResult(
                src, None, original_size, None,
                Status.SKIPPED_UNSUPPORTED, f"no handler for {fmt}",
            )

        if dst.exists() and not settings.overwrite:
            return CompressionResult(
                src, dst, original_size, None,
                Status.SKIPPED_EXISTS, "output exists (use --overwrite)",
            )

        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(f"{dst.name}.tmp{os.getpid()}")
        try:
            outcome = handler.compress(src, tmp, settings)
            compressed_size = tmp.stat().st_size

            if compressed_size >= original_size:
                return self._handle_not_smaller(
                    src, dst, tmp, fmt, original_size, settings
                )

            os.replace(tmp, dst)
            status = Status.TARGET_MISSED if outcome.target_missed else Status.OK
            result = CompressionResult(
                src, dst, original_size, compressed_size, status, outcome.message
            )
            if outcome.target_missed:
                result = self._try_convert_fallback(result, src, dst, fmt, settings)
            return result

        except EncryptedPdfError as exc:
            return CompressionResult(
                src, None, original_size, None, Status.SKIPPED_ENCRYPTED, str(exc)
            )
        except (CorruptFileError, CompressionError) as exc:
            return CompressionResult(
                src, None, original_size, None, Status.FAILED, str(exc)
            )
        except Exception as exc:
            log.exception("Unexpected error compressing %s", src)
            return CompressionResult(
                src, None, original_size, None, Status.FAILED,
                f"{type(exc).__name__}: {exc}",
            )
        finally:
            tmp.unlink(missing_ok=True)

    def _handle_not_smaller(
        self,
        src: Path,
        dst: Path,
        tmp: Path,
        fmt: str,
        original_size: int,
        settings: CompressionSettings,
    ) -> CompressionResult:
        """Compressed output would be >= original: never ship a worse file."""
        tmp.unlink(missing_ok=True)
        if settings.convert_fallback and fmt in CONVERTIBLE_TO_PNG:
            converted = self._convert_to_png(src, dst, settings)
            if converted is not None:
                return converted
        if settings.copy_skipped:
            shutil.copy2(src, dst)
            return CompressionResult(
                src, dst, original_size, original_size,
                Status.SKIPPED_LARGER, "already optimal; original copied",
            )
        return CompressionResult(
            src, None, original_size, None,
            Status.SKIPPED_LARGER, "compression would enlarge file",
        )

    def _try_convert_fallback(
        self,
        result: CompressionResult,
        src: Path,
        dst: Path,
        fmt: str,
        settings: CompressionSettings,
    ) -> CompressionResult:
        """After a TARGET_MISSED, offer the PNG escape hatch if enabled."""
        if not (settings.convert_fallback and fmt in CONVERTIBLE_TO_PNG):
            return result
        converted = self._convert_to_png(src, dst.with_suffix(".png"), settings)
        if converted is None or converted.compressed_size is None:
            return result
        if (
            result.compressed_size is not None
            and converted.compressed_size >= result.compressed_size
        ):
            converted.output.unlink(missing_ok=True)  # type: ignore[union-attr]
            return result
        dst.unlink(missing_ok=True)  # drop the weaker same-format attempt
        return converted

    def _convert_to_png(
        self, src: Path, dst: Path, settings: CompressionSettings
    ) -> CompressionResult | None:
        """Cross-format fallback: BMP/TIFF page 1 -> optimized PNG."""
        from .handlers import png as png_handler
        from .handlers.image_common import open_image

        try:
            img = open_image(src)
            handler = png_handler.PngHandler()
            data = handler.encode(img, settings.effective_quality, settings)
        except Exception as exc:
            log.debug("PNG fallback failed for %s: %s", src, exc)
            return None
        original_size = src.stat().st_size
        if len(data) >= original_size:
            return None
        dst = dst.with_suffix(".png")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        return CompressionResult(
            src, dst, original_size, len(data), Status.OK,
            "converted to PNG (--convert-fallback)",
        )
