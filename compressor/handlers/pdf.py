"""PDF handler (pure Python: pikepdf + Pillow).

What it does per pass:
  * re-encodes embedded raster images as JPEG at the requested quality
    (only kept when actually smaller than the original stream),
  * optionally downsamples very large images (``--allow-downscale``),
  * strips XMP + DocInfo metadata and page thumbnails (unless
    ``--keep-metadata``),
  * rewrites the file with full stream compression and object streams.

Target-size mode reuses the shared binary-search solver: each probe rebuilds
the PDF at a candidate quality into an in-memory buffer.

Deliberately untouched: image masks, images with exotic colour spaces that
Pillow can't decode, and soft masks (SMask objects keep transparency
working) — safety over a few extra kilobytes.
"""

from __future__ import annotations

import io
from pathlib import Path

import pikepdf
from pikepdf import Name, PdfImage
from PIL import Image

from ..config import CompressionSettings
from ..exceptions import CorruptFileError, EncryptedPdfError
from ..logging_setup import get_logger
from .base import BaseHandler, HandlerOutcome
from .image_common import solve_target_size

log = get_logger("pdf")

# In --allow-downscale mode, cap embedded images to this long edge (px).
DOWNSCALE_MAX_EDGE = 1500
# Don't bother re-encoding tiny images; overhead outweighs savings.
MIN_IMAGE_BYTES = 4096


def _reencode_images(pdf: pikepdf.Pdf, quality: int, allow_downscale: bool) -> int:
    """Re-encode raster images in-place; returns how many were replaced."""
    replaced = 0
    seen = set()  # images can be shared across pages
    for page in pdf.pages:
        for _, raw in page.images.items():
            key = raw.objgen if raw.objgen != (0, 0) else id(raw)
            if key in seen:
                continue
            seen.add(key)
            if _reencode_one(raw, quality, allow_downscale):
                replaced += 1
    return replaced


def _reencode_one(raw, quality: int, allow_downscale: bool) -> bool:
    try:
        if raw.get("/ImageMask", False):
            return False  # stencil masks are 1-bit by definition
        original_len = len(raw.read_raw_bytes())
        if original_len < MIN_IMAGE_BYTES:
            return False

        pil = PdfImage(raw).as_pil_image()
        if pil.mode == "CMYK":
            pil = pil.convert("RGB")
        elif pil.mode == "P":
            pil = pil.convert("RGB")
        elif pil.mode not in ("RGB", "L"):
            return False  # 1-bit / unusual modes: leave untouched

        if allow_downscale and max(pil.size) > DOWNSCALE_MAX_EDGE:
            ratio = DOWNSCALE_MAX_EDGE / max(pil.size)
            pil = pil.resize(
                (max(1, round(pil.width * ratio)), max(1, round(pil.height * ratio))),
                Image.Resampling.LANCZOS,
            )

        buf = io.BytesIO()
        pil.save(buf, format="JPEG", quality=quality, optimize=True)
        data = buf.getvalue()
        if len(data) >= original_len:
            return False  # not an improvement; keep the original stream

        raw.write(data, filter=Name("/DCTDecode"))
        raw.Width, raw.Height = pil.width, pil.height
        raw.BitsPerComponent = 8
        raw.ColorSpace = Name("/DeviceGray") if pil.mode == "L" else Name("/DeviceRGB")
        for stale in ("/DecodeParms", "/Decode", "/Filter2"):
            if stale in raw:
                del raw[stale]
        return True
    except Exception as exc:  # any single bad image must not sink the file
        log.debug("Skipping un-reencodable PDF image: %s", exc)
        return False


def _strip_metadata(pdf: pikepdf.Pdf) -> None:
    try:
        if "/Metadata" in pdf.Root:
            del pdf.Root.Metadata
        if "/Info" in pdf.trailer:
            del pdf.trailer.Info
    except Exception as exc:
        log.debug("Metadata strip skipped: %s", exc)
    for page in pdf.pages:
        if "/Thumb" in page:
            del page.Thumb


def _build(src: Path, quality: int, settings: CompressionSettings) -> tuple[bytes, int]:
    """One full compression pass at ``quality``; returns (pdf bytes, images replaced)."""
    with pikepdf.open(src) as pdf:
        replaced = _reencode_images(pdf, quality, settings.allow_downscale)
        if not settings.keep_metadata:
            _strip_metadata(pdf)
        buf = io.BytesIO()
        pdf.save(
            buf,
            compress_streams=True,
            recompress_flate=True,
            object_stream_mode=pikepdf.ObjectStreamMode.generate,
        )
        return buf.getvalue(), replaced


class PdfHandler(BaseHandler):
    format_name = "pdf"

    def compress(
        self, src: Path, dst: Path, settings: CompressionSettings
    ) -> HandlerOutcome:
        try:
            with pikepdf.open(src):
                pass
        except pikepdf.PasswordError as exc:
            raise EncryptedPdfError("PDF is password-protected") from exc
        except Exception as exc:
            raise CorruptFileError(f"Cannot parse PDF: {exc}") from exc

        replaced_at: dict[int, int] = {}

        def encode(quality: int) -> bytes:
            data, replaced = _build(src, quality, settings)
            replaced_at[quality] = replaced
            return data

        target = settings.target_for(src.stat().st_size)
        if target is None:
            quality = settings.effective_quality
            data, missed = encode(quality), False
        else:
            data, quality, missed = solve_target_size(
                encode, target, settings.quality_floor
            )

        dst.write_bytes(data)
        parts = [f"{replaced_at.get(quality, 0)} image(s) re-encoded"]
        if missed:
            parts.append("target unreachable at quality floor")
        return HandlerOutcome(target_missed=missed, message=", ".join(parts))
