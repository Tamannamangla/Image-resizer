# Image Resizer

A lightweight Python batch image resizer powered by **Pillow** with a local **Web UI** and optional standalone macOS `.app` packaging via **PyInstaller**.

## Features

- **Web Frontend (`web_app.py`)**: Drag-and-drop multi-image uploader, size presets, quality/prefix controls, before/after comparison cards, and instant downloads
- **CLI / Folder Mode (`image_resizer.py`)**: Batch-resizes `./input_images` → `./resized_images` or custom directories
- Preserves aspect ratio using high-quality Lanczos resampling
- Automatically applies EXIF orientation (`ImageOps.exif_transpose`) so phone photos stay upright
- Safely handles RGBA/palette images when exporting to JPEG
- Supports `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, and `.tiff`

## Quick Start

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### Run the Web Frontend

```bash
python web_app.py
```

Open `http://127.0.0.1:8765` in your browser.

### Run via CLI

Put your images in `input_images/` and run:

```bash
python image_resizer.py
```

Or pass custom options:

```bash
python image_resizer.py \
  --input ./input_images \
  --output ./resized_images \
  --max-size 1200 \
  --quality 85 \
  --prefix resized_
```

## Run Tests

```bash
python -m unittest discover -s tests -v
```

## Build macOS App (Optional)

```bash
pip install pyinstaller
pyinstaller image_resizer.spec
```
