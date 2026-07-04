"""Handler contract: one class per file format.

A handler receives a source path and a destination path (always a temp file
managed by the engine), performs the format-specific compression, writes the
result to ``dst``, and reports whether a byte target was missed. Everything
else — size comparison, atomic rename, larger-than-original handling,
error-to-result mapping — lives in the engine so handlers stay small.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from ..config import CompressionSettings


@dataclass
class HandlerOutcome:
    """What a handler reports back to the engine after writing ``dst``."""

    target_missed: bool = False
    message: str = ""


class BaseHandler(ABC):
    """Base class for all format handlers.

    Subclasses set ``format_name`` (the detection key) and implement
    :meth:`compress`. Register them with the ``@register`` decorator from
    ``compressor.handlers``.
    """

    #: Detection key from ``compressor.detection`` (e.g. ``"jpeg"``).
    format_name: str = ""

    @abstractmethod
    def compress(
        self, src: Path, dst: Path, settings: CompressionSettings
    ) -> HandlerOutcome:
        """Compress ``src`` into ``dst`` according to ``settings``.

        Must write a complete, valid file to ``dst``. Raise a
        ``CompressionError`` subclass on failure instead of returning.
        """
