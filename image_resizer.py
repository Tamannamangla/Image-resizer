"""Batch image resizer utility with EXIF orientation support and safe CLI/app defaults."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image, ImageOps

SUPPORTED_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif"})
JPEG_EXTENSIONS = frozenset({".jpg", ".jpeg"})


@dataclass(frozen=True)
class ResizeStats:
    """Summary counts from a batch resize run."""

    processed: int = 0
    skipped: int = 0
    failed: int = 0


def resolve_app_root() -> Path:
    """Return the root directory where default input/output folders should live."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        # For a macOS .app bundle (<app_root>/image_resizer.app/Contents/MacOS),
        # place input_images/ and resized_images/ next to the .app bundle.
        if exe_dir.name == "MacOS" and exe_dir.parent.name == "Contents":
            bundle_dir = exe_dir.parent.parent
            if bundle_dir.suffix == ".app":
                return bundle_dir.parent
        return exe_dir
    return Path(__file__).resolve().parent


def _prepare_for_save(img: Image.Image, target_ext: str) -> Image.Image:
    """Normalize orientation and color mode before saving."""
    transposed = ImageOps.exif_transpose(img)
    if target_ext.lower() in JPEG_EXTENSIONS and transposed.mode in ("RGBA", "LA", "P"):
        rgba = transposed.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[-1])
        return background
    if target_ext.lower() in JPEG_EXTENSIONS and transposed.mode != "RGB":
        return transposed.convert("RGB")
    return transposed


def resize_image(
    src_path: Path,
    dest_path: Path,
    max_size: tuple[int, int] = (1200, 1200),
    quality: int = 85,
) -> None:
    """Resize a single image in place within max_size bounds while preserving aspect ratio."""
    resampling = getattr(Image, "Resampling", Image).LANCZOS
    with Image.open(src_path) as img:
        prepared = _prepare_for_save(img, dest_path.suffix)
        prepared.thumbnail(max_size, resample=resampling)
        save_kwargs: dict[str, object] = {}
        if dest_path.suffix.lower() in JPEG_EXTENSIONS or dest_path.suffix.lower() == ".webp":
            save_kwargs["quality"] = quality
            save_kwargs["optimize"] = True
        prepared.save(dest_path, **save_kwargs)


def resize_directory(
    input_dir: Path,
    output_dir: Path,
    max_size: tuple[int, int] = (1200, 1200),
    quality: int = 85,
    prefix: str = "resized_",
) -> ResizeStats:
    """Resize all supported images in input_dir and write them to output_dir."""
    input_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    processed = 0
    skipped = 0
    failed = 0

    for entry in sorted(input_dir.iterdir()):
        if not entry.is_file():
            continue
        if entry.suffix.lower() not in SUPPORTED_EXTENSIONS:
            skipped += 1
            continue

        dest_path = output_dir / f"{prefix}{entry.name}"
        try:
            resize_image(entry, dest_path, max_size=max_size, quality=quality)
            processed += 1
        except (OSError, ValueError) as exc:
            print(f"⚠️  Skipped '{entry.name}': {exc}", file=sys.stderr)
            failed += 1

    return ResizeStats(processed=processed, skipped=skipped, failed=failed)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments while keeping zero-argument defaults for double-click runs."""
    app_root = resolve_app_root()
    parser = argparse.ArgumentParser(
        description="Batch-resize images while preserving aspect ratio and EXIF orientation."
    )
    parser.add_argument(
        "-i",
        "--input",
        type=Path,
        default=app_root / "input_images",
        help="Input directory containing images (default: ./input_images)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=app_root / "resized_images",
        help="Output directory for resized images (default: ./resized_images)",
    )
    parser.add_argument(
        "-s",
        "--max-size",
        type=int,
        default=None,
        help="Set both max width and max height in pixels (overrides --max-width/--max-height)",
    )
    parser.add_argument("--max-width", type=int, default=1200, help="Max width in pixels (default: 1200)")
    parser.add_argument("--max-height", type=int, default=1200, help="Max height in pixels (default: 1200)")
    parser.add_argument("-q", "--quality", type=int, default=85, help="JPEG/WebP quality 1-95 (default: 85)")
    parser.add_argument("--prefix", type=str, default="resized_", help="Filename prefix (default: resized_)")
    args = parser.parse_args(argv)

    if args.max_size is not None:
        args.max_width = args.max_size
        args.max_height = args.max_size
    if args.max_width <= 0 or args.max_height <= 0:
        parser.error("--max-width and --max-height must be positive integers")
    if not 1 <= args.quality <= 95:
        parser.error("--quality must be between 1 and 95")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    """Run batch image resizing from CLI arguments."""
    args = parse_args(argv)
    stats = resize_directory(
        input_dir=args.input,
        output_dir=args.output,
        max_size=(args.max_width, args.max_height),
        quality=args.quality,
        prefix=args.prefix,
    )
    print(
        f"✅ Done! Processed: {stats.processed}, Skipped: {stats.skipped}, Failed: {stats.failed}. "
        f"Output folder: '{args.output}'"
    )
    return 1 if stats.failed > 0 and stats.processed == 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
