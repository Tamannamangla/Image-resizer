"""Unit tests for image_resizer, web_app, and app entrypoint."""

import base64
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock
from urllib.request import ProxyHandler, Request, build_opener

from PIL import Image

import api.index as vercel_entrypoint
import app as app_entrypoint
import image_resizer
import web_app


class TestImageResizer(unittest.TestCase):
    """Tests for batch resizing, orientation handling, and root path resolution."""

    def test_resize_directory_preserves_aspect_ratio_and_skips_non_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_dir = root / "in"
            output_dir = root / "out"
            input_dir.mkdir()

            Image.new("RGBA", (2400, 1200), (255, 0, 0, 128)).save(input_dir / "wide.png")
            Image.new("RGB", (1600, 2000), (0, 128, 255)).save(input_dir / "tall.jpg")
            Image.new("RGB", (400, 300), (0, 255, 0)).save(input_dir / "small.webp")
            (input_dir / "notes.txt").write_text("ignore me", encoding="utf-8")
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
            exif[274] = 6
            img.save(src, exif=exif)

            image_resizer.resize_image(src, dest, max_size=(1200, 1200))

            with Image.open(dest) as out_img:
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


class TestWebApp(unittest.TestCase):
    """Tests for the HTTP server, /api/resize endpoint, and WSGI app entrypoint."""

    def test_serves_ui_and_resizes_uploaded_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            server = web_app.create_server(host="127.0.0.1", port=0, output_dir=out_dir)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            opener = build_opener(ProxyHandler({}))
            try:
                with opener.open(f"http://127.0.0.1:{port}/") as resp:
                    self.assertEqual(resp.status, 200)
                    html = resp.read().decode("utf-8")
                    self.assertIn("Image Resizer", html)

                buf = BytesIO()
                Image.new("RGB", (1600, 800), (200, 100, 50)).save(buf, format="PNG")
                data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

                req = Request(
                    f"http://127.0.0.1:{port}/api/resize",
                    data=json.dumps(
                        {
                            "images": [{"name": "sample.png", "dataUrl": data_url}],
                            "maxWidth": 800,
                            "maxHeight": 800,
                            "quality": 85,
                            "prefix": "web_",
                            "saveToFolder": True,
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req) as resp:
                    self.assertEqual(resp.status, 200)
                    body = json.loads(resp.read().decode("utf-8"))

                self.assertEqual(len(body["results"]), 1)
                item = body["results"][0]
                self.assertIsNone(item["error"])
                self.assertEqual(item["outputName"], "web_sample.png")
                self.assertEqual((item["originalWidth"], item["originalHeight"]), (1600, 800))
                self.assertEqual((item["width"], item["height"]), (800, 400))
                self.assertTrue((out_dir / "web_sample.png").is_file())
            finally:
                server.shutdown()
                server.server_close()

    def test_wsgi_app_entrypoint_routes_and_resizes(self) -> None:
        captured: list[tuple[str, list[tuple[str, str]]]] = []

        def start_response(status: str, headers: list[tuple[str, str]]) -> None:
            captured.append((status, headers))

        body = b"".join(vercel_entrypoint.app({"REQUEST_METHOD": "GET", "PATH_INFO": "/api/index"}, start_response))
        self.assertTrue(captured[0][0].startswith("200 "))
        self.assertIn(b"Image Resizer", body)

        captured.clear()
        body = b"".join(app_entrypoint.app({"REQUEST_METHOD": "GET", "PATH_INFO": "/"}, start_response))
        self.assertTrue(captured[0][0].startswith("200 "))
        self.assertIn(b"Image Resizer", body)

        captured.clear()
        buf = BytesIO()
        Image.new("RGB", (1000, 500), (10, 20, 30)).save(buf, format="PNG")
        payload = json.dumps(
            {
                "images": [
                    {
                        "name": "wsgi.png",
                        "dataUrl": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"),
                    }
                ],
                "maxWidth": 500,
                "maxHeight": 500,
            }
        ).encode("utf-8")
        resp_bytes = b"".join(
            app_entrypoint.app(
                {
                    "REQUEST_METHOD": "POST",
                    "PATH_INFO": "/api/resize",
                    "CONTENT_LENGTH": str(len(payload)),
                    "wsgi.input": BytesIO(payload),
                },
                start_response,
            )
        )
        self.assertTrue(captured[0][0].startswith("200 "))
        result = json.loads(resp_bytes.decode("utf-8"))["results"][0]
        self.assertEqual((result["width"], result["height"]), (500, 250))


if __name__ == "__main__":
    unittest.main()
