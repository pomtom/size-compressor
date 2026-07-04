# Generic Compressor

Format-preserving compression for common file types. A JPEG in, a (smaller)
JPEG out — same for PNG, WebP, GIF, TIFF, BMP, and PDF. Originals are never
touched; results go to a separate output folder with a per-file report.

## Features

- **Three compression modes** (pick one):
  - Quality level `-q 1..100` (default: 80)
  - Target file size `-t 500KB` / `-t 2MB`
  - Reduce by percent `-p 40%`
- **Smart per-format logic** — JPEG re-encoding with progressive/optimized
  Huffman, PNG/GIF palette quantization, JPEG-in-TIFF for photographic
  TIFFs, PDF embedded-image re-encoding + metadata/thumbnail stripping.
- **Batch & recursive** — single files, multiple files, whole folder trees,
  processed in parallel.
- **Never-worse guarantee** — if compression would enlarge a file, the
  original is copied to the output folder instead (status `SKIPPED_LARGER`).
- **CLI and a simple Tkinter GUI.**

## Quick start (this repo's pre-built environment)

This project ships with a ready `.venv` (Python 3.12, all dependencies, and
the `gencompress` command already installed). From the project root in
PowerShell:

```powershell
# compress one file at default quality 80 -> .\compressed\
.\.venv\Scripts\gencompress.exe photo.jpg

# compress a whole folder tree, 40% smaller
.\.venv\Scripts\gencompress.exe C:\path\to\folder --recursive --reduce 40%

# launch the GUI
.\.venv\Scripts\gencompress.exe --gui
```

Tip: activate the venv once per session and drop the long prefix:

```powershell
.\.venv\Scripts\Activate.ps1
gencompress photo.jpg -t 500KB
```

> Note for this machine: there is no system-wide Python; use the `.venv`
> as shown above. If you ever recreate the environment with `uv`, set
> `$env:UV_SYSTEM_CERTS = "1"` first (corporate TLS interception).

## Installation (fresh machine)

Requires Python 3.10+.

```
pip install -r requirements.txt
```

or install as a package (adds the `gencompress` / `gencompress-gui` commands):

```
pip install .
```

Without installing, run it as a module from the project root:
`python -m compressor ...`

## Usage

```
gencompress photo.jpg                          # quality 80 -> ./compressed/
gencompress a.png b.png -q 70 -o out/          # explicit quality + output dir
gencompress scan.pdf --target-size 500KB       # hit a byte budget
gencompress ./photos --recursive --reduce 40%  # whole tree, 40% smaller
gencompress big.tif -t 1MB --allow-downscale   # may lower resolution too
gencompress ./docs -r --workers 8 --json       # parallel + JSON report
gencompress --gui                              # graphical interface
```

Key options:

| Option | Meaning |
|---|---|
| `-q/--quality N` | quality 1–100 (default 80) |
| `-t/--target-size SIZE` | target size per file (`500KB`, `2MB`) |
| `-p/--reduce PCT` | shrink each file by this percent |
| `-o/--output DIR` | output folder (default `./compressed`) |
| `-r/--recursive` | descend into subfolders |
| `--keep-metadata` | keep EXIF/XMP/DocInfo (stripped by default) |
| `--allow-downscale` | permit resolution reduction to hit a target |
| `--convert-fallback` | allow BMP/TIFF → PNG when in-format compression can't meet the goal |
| `--overwrite` | replace existing output files |
| `--workers N` | parallel processes (`1` = sequential) |
| `--json` | machine-readable results |
| `-v` / `--log-file F` | debug console output / DEBUG log file |

Exit codes: `0` all files OK, `2` at least one file failed or missed its
target, other non-zero values indicate usage errors.

## How each format is compressed

| Format | Technique |
|---|---|
| JPEG | Re-encode at the chosen quality, `optimize` + `progressive`, 4:2:0 chroma below q75. EXIF orientation is baked into the pixels first. |
| PNG | q ≥ 90: strictly lossless (max deflate, ancillary chunks dropped). q < 90: palette quantization (256→16 colours), alpha preserved. |
| WebP | Lossy re-encode at max effort; lossless sources stay lossless at q ≥ 90. Animation preserved. |
| GIF | Palette reduction + frame-delta optimization; timings and loop count preserved. |
| TIFF | Photos: JPEG-in-TIFF at the chosen quality. Bilevel scans: Group 4. Everything else: lossless LZW. Multi-page preserved. |
| BMP | Bit-depth reduction (24 → 8 bpp palette) below q90. See caveat below. |
| PDF | Embedded raster images re-encoded as JPEG (kept only when smaller), streams recompressed, object streams generated, XMP/DocInfo metadata and page thumbnails stripped. Encrypted PDFs are skipped. |

**Target-size mode** binary-searches the quality knob in memory (a handful
of trial encodes) and writes the highest quality that fits the budget. If
even the quality floor (default 20) overshoots, the best effort is saved
and reported as `TARGET_MISSED` (exit code 2). Add `--allow-downscale` to
also shrink resolution until the target fits.

## FAQ / caveats

**Why does my BMP barely shrink?** BMP is an uncompressed format; the only
in-format saving is palette conversion. Use `--convert-fallback` to allow
BMP → PNG (lossless pixels, much smaller file, different extension).

**Is PNG compression lossless?** At quality ≥ 90, yes, pixel-identical.
Below 90 the quality knob means colour quantization — visually close but
not identical. That trade-off is what makes target-size mode work for PNG.

**What happens to metadata?** EXIF/XMP/DocInfo is stripped by default
(smaller files, no accidental GPS leaks). ICC colour profiles are always
kept, and orientation is applied to the pixels before stripping so images
never come out rotated. Use `--keep-metadata` to keep everything.

**Signed or encrypted PDFs?** Skipped with status `SKIPPED_ENCRYPTED` —
recompressing a signed document would invalidate its signature, and
encrypted files would need their password.

## Extending to new formats

1. Create `compressor/handlers/myformat.py` with a `BaseHandler` subclass
   (implement `compress(src, dst, settings)`, set `format_name`).
2. Add its magic bytes/extension to `compressor/detection.py`.
3. Register it in `compressor/handlers/__init__.py`.

The engine takes care of atomic writes, the never-worse guarantee, error
mapping, and reporting.

## Project layout

```
compressor/
├── cli.py               # argparse CLI
├── config.py            # settings model + size parsing
├── engine.py            # detect -> dispatch -> atomic write
├── detection.py         # magic-byte file-type detection
├── batch.py             # input collection + parallel execution
├── results.py           # result model + table/JSON reports
├── handlers/            # one module per format + shared solver
└── gui/app.py           # Tkinter interface
```
