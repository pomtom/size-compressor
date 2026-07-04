"""GenericCompressor: format-preserving compression for images and PDFs.

Public API:
    >>> from compressor import CompressionEngine, make_settings
    >>> engine = CompressionEngine()
    >>> result = engine.compress_file(src, dst, make_settings(quality=70))
"""

__version__ = "1.0.0"

from .config import CompressionSettings, make_settings  # noqa: F401
from .engine import CompressionEngine  # noqa: F401
from .results import CompressionResult, Status  # noqa: F401
