"""Result model and end-of-run reporting (human table + JSON)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class Status(str, Enum):
    """Outcome of compressing a single file."""

    OK = "OK"
    TARGET_MISSED = "TARGET_MISSED"
    SKIPPED_LARGER = "SKIPPED_LARGER"
    SKIPPED_UNSUPPORTED = "SKIPPED_UNSUPPORTED"
    SKIPPED_ENCRYPTED = "SKIPPED_ENCRYPTED"
    SKIPPED_EXISTS = "SKIPPED_EXISTS"
    FAILED = "FAILED"


#: Statuses that should make the process exit non-zero.
PROBLEM_STATUSES = {Status.TARGET_MISSED, Status.FAILED}


@dataclass
class CompressionResult:
    """Everything we know about one file after processing it."""

    source: Path
    output: Path | None
    original_size: int
    compressed_size: int | None
    status: Status
    message: str = ""

    @property
    def percent_saved(self) -> float:
        if not self.original_size or self.compressed_size is None:
            return 0.0
        return (1 - self.compressed_size / self.original_size) * 100


@dataclass
class RunSummary:
    """Aggregated results for a whole batch."""

    results: list[CompressionResult] = field(default_factory=list)

    def add(self, result: CompressionResult) -> None:
        self.results.append(result)

    @property
    def exit_code(self) -> int:
        return 2 if any(r.status in PROBLEM_STATUSES for r in self.results) else 0


def format_size(num_bytes: int | None) -> str:
    """Render a byte count as a short human string (e.g. ``1.4 MB``)."""
    if num_bytes is None:
        return "-"
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def render_table(summary: RunSummary) -> str:
    """Build the aligned results table with a totals line."""
    headers = ("File", "Original", "Compressed", "Saved", "Status")
    rows = []
    for r in summary.results:
        saved = f"{r.percent_saved:.1f}%" if r.compressed_size is not None else "-"
        rows.append((
            r.source.name,
            format_size(r.original_size),
            format_size(r.compressed_size),
            saved,
            r.status.value + (f" ({r.message})" if r.message else ""),
        ))

    widths = [max(len(h), *(len(row[i]) for row in rows)) if rows else len(h)
              for i, h in enumerate(headers)]
    lines = [
        "  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)),
        "  ".join("-" * w for w in widths),
    ]
    lines += ["  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row))
              for row in rows]

    done = [r for r in summary.results if r.compressed_size is not None]
    total_in = sum(r.original_size for r in done)
    total_out = sum(r.compressed_size for r in done)  # type: ignore[misc]
    if total_in:
        pct = (1 - total_out / total_in) * 100
        lines.append(
            f"\nTotal: {format_size(total_in)} -> {format_size(total_out)} "
            f"({pct:.1f}% saved, {len(done)}/{len(summary.results)} files written)"
        )
    return "\n".join(lines)


def render_json(summary: RunSummary) -> str:
    """Machine-readable results for ``--json``."""
    payload = [
        {
            "source": str(r.source),
            "output": str(r.output) if r.output else None,
            "original_size": r.original_size,
            "compressed_size": r.compressed_size,
            "percent_saved": round(r.percent_saved, 2),
            "status": r.status.value,
            "message": r.message,
        }
        for r in summary.results
    ]
    return json.dumps(payload, indent=2)
