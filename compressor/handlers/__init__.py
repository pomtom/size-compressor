"""Handler registry.

Adding a new format later = write a module with a ``BaseHandler`` subclass,
decorate it with ``@register``, and import it below. Detection keys live in
``compressor.detection``.
"""

from __future__ import annotations

from .base import BaseHandler, HandlerOutcome

_REGISTRY: dict[str, type[BaseHandler]] = {}


def register(cls: type[BaseHandler]) -> type[BaseHandler]:
    """Class decorator: make a handler discoverable by its format_name."""
    if not cls.format_name:
        raise ValueError(f"{cls.__name__} must set format_name")
    _REGISTRY[cls.format_name] = cls
    return cls


def get_handler(format_name: str) -> BaseHandler | None:
    """Instantiate the handler for a detection key, or None if unsupported."""
    cls = _REGISTRY.get(format_name)
    return cls() if cls else None


def supported_formats() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))


# Import handler modules so their @register decorators run.
from . import bmp as _bmp  # noqa: E402
from . import gif as _gif  # noqa: E402
from . import jpeg as _jpeg  # noqa: E402
from . import pdf as _pdf  # noqa: E402
from . import png as _png  # noqa: E402
from . import tiff as _tiff  # noqa: E402
from . import webp as _webp  # noqa: E402

register(_jpeg.JpegHandler)
register(_png.PngHandler)
register(_webp.WebpHandler)
register(_gif.GifHandler)
register(_tiff.TiffHandler)
register(_bmp.BmpHandler)
register(_pdf.PdfHandler)

__all__ = [
    "BaseHandler",
    "HandlerOutcome",
    "register",
    "get_handler",
    "supported_formats",
]
