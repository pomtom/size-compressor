"""Typed exceptions used across the compressor package.

Handlers raise these; the engine/batch layers convert them into per-file
``CompressionResult`` entries so a single bad file never aborts a batch run.
"""


class CompressionError(Exception):
    """Base class for all errors raised by this package."""


class UnsupportedFormatError(CompressionError):
    """The file type is not supported by any registered handler."""


class CorruptFileError(CompressionError):
    """The file could not be parsed/decoded (truncated, malformed, ...)."""


class EncryptedPdfError(CompressionError):
    """The PDF is password-protected and cannot be recompressed."""


class OutputExistsError(CompressionError):
    """The output file already exists and --overwrite was not given."""
