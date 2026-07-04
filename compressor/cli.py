"""Command-line interface.

Examples:
    gencompress photo.jpg
    gencompress *.png -q 70 -o out/
    gencompress scan.pdf --target-size 500KB
    gencompress ./photos --recursive --reduce 40%
    gencompress big.tif --target-size 1MB --allow-downscale
    gencompress ./docs -r --workers 8 --json --log-file run.log
    gencompress --gui
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .batch import collect_jobs, default_workers, run_batch
from .config import make_settings, parse_percent, parse_size
from .logging_setup import get_logger, setup_logging
from .results import RunSummary, render_json, render_table

log = get_logger("cli")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gencompress",
        description="Compress images (JPEG/PNG/WebP/GIF/TIFF/BMP) and PDFs "
                    "while keeping their original format.",
        epilog="Exactly one of -q/-t/-p may be given; default is quality 80.",
    )
    parser.add_argument("inputs", nargs="*", type=Path,
                        help="files and/or folders to compress")
    parser.add_argument("--version", action="version", version=__version__)

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("-q", "--quality", type=int, metavar="1-100",
                      help="quality level (default 80)")
    mode.add_argument("-t", "--target-size", metavar="SIZE",
                      help="target output size per file, e.g. 500KB or 2MB")
    mode.add_argument("-p", "--reduce", metavar="PCT",
                      help="reduce each file by this percent, e.g. 40 or 40%%")

    parser.add_argument("-o", "--output", type=Path, default=Path("compressed"),
                        help="output folder (default: ./compressed)")
    parser.add_argument("-r", "--recursive", action="store_true",
                        help="descend into subfolders of folder inputs")
    parser.add_argument("--keep-metadata", action="store_true",
                        help="preserve EXIF/XMP/DocInfo (stripped by default)")
    parser.add_argument("--allow-downscale", action="store_true",
                        help="permit resolution reduction to hit a size target")
    parser.add_argument("--convert-fallback", action="store_true",
                        help="allow BMP/TIFF -> PNG when same-format compression "
                             "cannot meet the goal (changes the extension)")
    parser.add_argument("--overwrite", action="store_true",
                        help="overwrite existing files in the output folder")
    parser.add_argument("--no-copy-skipped", action="store_true",
                        help="do not copy originals that are already optimal "
                             "into the output folder")
    parser.add_argument("--workers", type=int, default=None, metavar="N",
                        help=f"parallel processes (default {default_workers()}; "
                             "1 = sequential)")
    parser.add_argument("--json", action="store_true",
                        help="print machine-readable JSON results")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="debug-level console output")
    parser.add_argument("--log-file", type=Path, help="also log (DEBUG) to this file")
    parser.add_argument("--gui", action="store_true",
                        help="launch the graphical interface")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(verbose=args.verbose, log_file=args.log_file)

    if args.gui:
        from .gui.app import run_gui
        run_gui()
        return 0

    if not args.inputs:
        parser.error("no input files or folders given (or use --gui)")

    try:
        settings = make_settings(
            quality=args.quality,
            target_size_bytes=parse_size(args.target_size) if args.target_size else None,
            reduce_percent=parse_percent(args.reduce) if args.reduce else None,
            keep_metadata=args.keep_metadata,
            allow_downscale=args.allow_downscale,
            convert_fallback=args.convert_fallback,
            overwrite=args.overwrite,
            copy_skipped=not args.no_copy_skipped,
        )
    except ValueError as exc:
        parser.error(str(exc))

    jobs, pre_skipped = collect_jobs(args.inputs, args.output, args.recursive)
    if not jobs and not pre_skipped:
        log.error("No files found to compress.")
        return 1

    summary = RunSummary()
    for result in pre_skipped:
        summary.add(result)

    progress_bar = None
    if jobs and not args.json and sys.stderr.isatty():
        try:
            from tqdm import tqdm
            progress_bar = tqdm(total=len(jobs), unit="file", desc="Compressing")
        except ImportError:
            pass

    try:
        for result in run_batch(jobs, settings, workers=args.workers):
            summary.add(result)
            if progress_bar:
                progress_bar.update(1)
    finally:
        if progress_bar:
            progress_bar.close()

    print(render_json(summary) if args.json else render_table(summary))
    return summary.exit_code


if __name__ == "__main__":
    sys.exit(main())
