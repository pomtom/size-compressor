"""Input collection and (optionally parallel) batch execution.

Output layout rules:
  * a directory input mirrors its internal structure under the output dir,
  * loose file inputs land flat in the output dir,
  * anything already inside the output dir is excluded from scanning so a
    run can never re-compress its own results.
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Iterable, Iterator

from .config import CompressionSettings
from .detection import SUPPORTED_EXTENSIONS
from .engine import CompressionEngine
from .logging_setup import get_logger
from .results import CompressionResult, Status

log = get_logger("batch")

ProgressCallback = Callable[[CompressionResult, int, int], None]


def default_workers() -> int:
    return min(4, os.cpu_count() or 1)


def collect_jobs(
    inputs: Iterable[Path],
    output_dir: Path,
    recursive: bool,
) -> tuple[list[tuple[Path, Path]], list[CompressionResult]]:
    """Resolve inputs into (source, destination) pairs.

    Returns the job list plus pre-made SKIPPED results for inputs that
    can't be processed (missing paths, unsupported extensions) so the final
    report accounts for every input the user named.
    """
    jobs: list[tuple[Path, Path]] = []
    skipped: list[CompressionResult] = []
    seen: set[Path] = set()
    out_resolved = output_dir.resolve()

    def add(src: Path, dst: Path) -> None:
        key = src.resolve()
        if key in seen or key.is_relative_to(out_resolved):
            return
        seen.add(key)
        if src.suffix.lower() in SUPPORTED_EXTENSIONS:
            jobs.append((src, dst))
        else:
            skipped.append(CompressionResult(
                src, None, src.stat().st_size, None,
                Status.SKIPPED_UNSUPPORTED, f"unsupported extension {src.suffix!r}",
            ))

    for raw in inputs:
        path = Path(raw)
        if path.is_dir():
            walker = path.rglob("*") if recursive else path.glob("*")
            for f in sorted(walker):
                if f.is_file():
                    add(f, output_dir / f.relative_to(path))
        elif path.is_file():
            add(path, output_dir / path.name)
        else:
            skipped.append(CompressionResult(
                path, None, 0, None, Status.FAILED, "path does not exist",
            ))
    return jobs, skipped


def _compress_one(args: tuple[Path, Path, CompressionSettings]) -> CompressionResult:
    """Top-level worker so it stays picklable for ProcessPoolExecutor."""
    src, dst, settings = args
    return CompressionEngine().compress_file(src, dst, settings)


def run_batch(
    jobs: list[tuple[Path, Path]],
    settings: CompressionSettings,
    workers: int | None = None,
    progress: ProgressCallback | None = None,
) -> Iterator[CompressionResult]:
    """Execute all jobs, yielding results as they complete.

    ``workers=1`` (or a single job) runs sequentially in-process — this is
    also what the GUI uses from its worker thread.
    """
    workers = workers or default_workers()
    total = len(jobs)
    done = 0

    if workers <= 1 or total <= 1:
        for src, dst, in jobs:
            result = _compress_one((src, dst, settings))
            done += 1
            if progress:
                progress(result, done, total)
            yield result
        return

    with ProcessPoolExecutor(max_workers=min(workers, total)) as pool:
        futures = [pool.submit(_compress_one, (src, dst, settings))
                   for src, dst in jobs]
        for future in as_completed(futures):
            result = future.result()
            done += 1
            if progress:
                progress(result, done, total)
            yield result
