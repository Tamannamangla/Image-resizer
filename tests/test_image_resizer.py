"""Unit tests for image_resizer."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from PIL import Image

import image_resizer


class TestImageResizer(unittest.TestCase):
    """Tests for batch resizing, orientation handling, and root path resolution."""

    def test_resize_directory_preserves_aspect_ratio_and_skips_non_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_dir = root / "in"
            output_dir = root / "out"
            input_dir.mkdir()

            # Oversized landscape PNG with alpha channel
            Image.new("RGBA", (2400, 1200), (255, 0, 0, 128)).save(input_dir / "wide.png")
            # Oversized portrait JPEG
            Image.new("RGB", (1600, 2000), (0, 128, 255)).save(input_dir / "tall.jpg")
            # Small image should not be upscaled
            Image.new("RGB", (400, 300), (0, 255, 0)).save(input_dir / "small.webp")
            # Non-image file should be skipped
            (input_dir / "notes.txt").write_text("ignore me", encoding="utf-8")
            # Corrupt image should be counted as failed without crashing batch
            (input_dir / "broken.jpg").write_bytes(b"not-a-valid-jpeg")

            stats = image_resizer.resize_directory(input_dir, output_dir, max_size=(1200, 1200))

            self.assertEqual(stats.processed, 3)
            self.assertEqual(stats.skipped, 1)
            self.assertEqual(stats.failed, 1)

            with Image.open(output_dir / "resized_wide.png") as im:
                self.assertEqual(im.size, (1200, 600))
            with Image.open(output_dir / "resized_tall.jpg") as im:
                self.assertEqual(im.size, (960, 1200))
            with Image.open(output_dir / "resized_small.webp") as im:
                self.assertEqual(im.size, (400, 300))

            # RGBA source saved to .jpg converts cleanly to RGB without OSError
            out_jpg = root / "converted.jpg"
            image_resizer.resize_image(input_dir / "wide.png", out_jpg, max_size=(800, 800))
            with Image.open(out_jpg) as im:
                self.assertEqual(im.mode, "RGB")
                self.assertEqual(im.size, (800, 400))

    def test_exif_orientation_is_applied(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "rotated.jpg"
            dest = root / "out.jpg"

            img = Image.new("RGB", (2000, 1000), (10, 20, 30))
            exif = img.getexif()
            exif[274] = 6  # Rotate 90 degrees CW (270 CCW)
            img.save(src, exif=exif)

            image_resizer.resize_image(src, dest, max_size=(1200, 1200))

            with Image.open(dest) as out_img:
                # 2000x1000 rotated 90 deg becomes 1000x2000, then scaled to 600x1200
                self.assertEqual(out_img.size, (600, 1200))

    def test_resolve_app_root_for_frozen_macos_bundle(self) -> None:
        fake_exe = "/tmp/myfolder/image_resizer.app/Contents/MacOS/image_resizer"
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(
            sys, "executable", fake_exe
        ):
            self.assertEqual(image_resizer.resolve_app_root(), Path("/tmp/myfolder").resolve())

    def test_parse_args_validation(self) -> None:
        args = image_resizer.parse_args(["--max-size", "800", "--quality", "90", "--prefix", "sm_"])
        self.assertEqual((args.max_width, args.max_height), (800, 800))
        self.assertEqual(args.quality, 90)
        self.assertEqual(args.prefix, "sm_")

        with self.assertRaises(SystemExit):
            image_resizer.parse_args(["--quality", "120"])


if __name__ == "__main__":
    unittest.main()
