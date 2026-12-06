# Image Resizer

A lightweight Python batch image resizer powered by **Pillow** and packagable as a standalone macOS `.app` with **PyInstaller**.

## Features

- Preserves aspect ratio using high-quality Lanczos resampling
- Automatically applies EXIF orientation (`ImageOps.exif_transpose`) so phone photos don't rotate sideways
- Safely handles RGBA/palette images when exporting to JPEG (composites onto a white background)
- Supports `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, and `.tiff`
- Skips non-image files and reports corrupt files without aborting the batch
- Works both with zero-argument defaults (`./input_images` → `./resized_images`) and custom CLI flags

## Quick Start

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Put your images in `input_images/` and run:

```bash
python image_resizer.py
```

Resized images are saved to `resized_images/` with the `resized_` prefix.

## CLI Options

```bash
python image_resizer.py \
  --input ./input_images \
  --output ./resized_images \
  --max-size 1200 \
  --quality 85 \
  --prefix resized_
```

| Flag | Default | Description |
| --- | --- | --- |
| `-i`, `--input` | `./input_images` | Source folder of images |
| `-o`, `--output` | `./resized_images` | Destination folder |
| `-s`, `--max-size` | `1200` | Max width and height (px) |
| `--max-width` / `--max-height` | `1200` | Separate max width/height (px) |
| `-q`, `--quality` | `85` | JPEG/WebP output quality (`1–95`) |
| `--prefix` | `resized_` | Output filename prefix |

## Run Tests

```bash
python -m unittest discover -s tests -v
```

## Build macOS App (Optional)

```bash
pip install pyinstaller
pyinstaller image_resizer.spec
```
