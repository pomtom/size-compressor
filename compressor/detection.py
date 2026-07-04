"""File-type detection via magic bytes, with extension fallback.

Magic bytes win over the extension: a PNG renamed to ``.jpg`` is treated as
a PNG (with a warning), so the right handler always sees the right data.
"""

from __future__ import annotations

from pathlib import Path

from .logging_setup import get_logger

log = get_logger("detection")

# format key -> tuple of (offset, signature) alternatives
_MAGIC: dict[str, tuple[tuple[int, bytes], ...]] = {
    "jpeg": ((0, b"\xff\xd8\xff"),),
    "png": ((0, b"\x89PNG\r\n\x1a\n"),),
    "gif": ((0, b"GIF87a"), (0, b"GIF89a")),
    "bmp": ((0, b"BM"),),
    "tiff": ((0, b"II*\x00"), (0, b"MM\x00*")),
    "webp": ((8, b"WEBP"),),  # RIFF container: bytes 8-11 say WEBP
    "pdf": ((0, b"%PDF"),),
}

_EXTENSION_MAP = {
    ".jpg": "jpeg", ".jpeg": "jpeg", ".jpe": "jpeg", ".jfif": "jpeg",
    ".png": "png",
    ".gif": "gif",
    ".bmp": "bmp", ".dib": "bmp",
    ".tif": "tiff", ".tiff": "tiff",
    ".webp": "webp",
    ".pdf": "pdf",
}

#: Extensions the batch collector considers candidates for compression.
SUPPORTED_EXTENSIONS = frozenset(_EXTENSION_MAP)


def detect_format(path: Path) -> str | None:
    """Return the format key (``"jpeg"``, ``"pdf"``, ...) or ``None``.

    Reads the first 16 bytes; if the sniffed type disagrees with the
    extension we trust the bytes and log a warning.
    """
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except OSError as exc:
        log.warning("Cannot read %s: %s", path, exc)
        return None

    sniffed = None
    for fmt, signatures in _MAGIC.items():
        if any(head[off:off + len(sig)] == sig for off, sig in signatures):
            # RIFF prefix check so random "BM"-ish data doesn't hit webp
            if fmt == "webp" and not head.startswith(b"RIFF"):
                continue
            sniffed = fmt
            break

    from_ext = _EXTENSION_MAP.get(path.suffix.lower())
    if sniffed and from_ext and sniffed != from_ext:
        log.warning(
            "%s: extension says %s but content is %s; treating as %s",
            path.name, from_ext, sniffed, sniffed,
        )
    return sniffed or from_ext
