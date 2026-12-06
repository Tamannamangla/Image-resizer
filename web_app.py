"""Lightweight local web frontend server for the batch image resizer."""

from __future__ import annotations

import argparse
import base64
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
from typing import Any

import image_resizer

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_REQUEST_BYTES = 50 * 1024 * 1024  # 50 MB per request


def _decode_data_url(data_url: str) -> bytes:
    """Decode a base64 data URL (or raw base64 string) into bytes."""
    payload = data_url.split(",", 1)[1] if "," in data_url else data_url
    return base64.b64decode(payload, validate=True)


def _encode_data_url(raw_bytes: bytes, ext: str) -> str:
    """Encode image bytes as a base64 data URL."""
    mime, _ = mimetypes.guess_type(f"file{ext}")
    mime = mime or "application/octet-stream"
    encoded = base64.b64encode(raw_bytes).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def process_resize_payload(
    payload: dict[str, Any],
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Validate an API resize payload and return per-file results."""
    images = payload.get("images")
    if not isinstance(images, list) or not images:
        raise ValueError("'images' must be a non-empty list")

    max_width = int(payload.get("maxWidth", 1200))
    max_height = int(payload.get("maxHeight", 1200))
    quality = int(payload.get("quality", 85))
    prefix = str(payload.get("prefix", "resized_"))
    save_to_folder = bool(payload.get("saveToFolder", False))

    if max_width <= 0 or max_height <= 0:
        raise ValueError("maxWidth and maxHeight must be positive integers")
    if not 1 <= quality <= 95:
        raise ValueError("quality must be between 1 and 95")

    results: list[dict[str, Any]] = []
    target_dir = output_dir or (image_resizer.resolve_app_root() / "resized_images")

    for item in images:
        safe_name = Path(str(item.get("name", "image.png"))).name
        ext = Path(safe_name).suffix.lower() or ".png"
        out_name = f"{prefix}{safe_name}"
        try:
            raw_bytes = _decode_data_url(str(item.get("dataUrl", "")))
            resized = image_resizer.resize_image_bytes(
                raw_bytes,
                target_ext=ext,
                max_size=(max_width, max_height),
                quality=quality,
            )
            saved_path: str | None = None
            if save_to_folder:
                target_dir.mkdir(parents=True, exist_ok=True)
                dest = target_dir / out_name
                dest.write_bytes(resized.data)
                saved_path = str(dest)

            results.append(
                {
                    "name": safe_name,
                    "outputName": out_name,
                    "originalWidth": resized.original_size[0],
                    "originalHeight": resized.original_size[1],
                    "width": resized.resized_size[0],
                    "height": resized.resized_size[1],
                    "originalBytes": len(raw_bytes),
                    "resizedBytes": len(resized.data),
                    "dataUrl": _encode_data_url(resized.data, ext),
                    "savedPath": saved_path,
                    "error": None,
                }
            )
        except (OSError, ValueError) as exc:
            results.append({"name": safe_name, "outputName": out_name, "error": str(exc)})

    return {"results": results}


class ResizerRequestHandler(BaseHTTPRequestHandler):
    """HTTP handler serving the web UI and /api/resize endpoint."""

    output_dir: Path | None = None

    def log_message(self, format: str, *args: object) -> None:  # noqa: A003
        """Suppress noisy default HTTP access logs during tests."""

    def _send_json(self, status: HTTPStatus, body: dict[str, Any]) -> None:
        encoded = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "/index.html"):
            index_path = WEB_DIR / "index.html"
            content = index_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        if self.path == "/api/health":
            self._send_json(HTTPStatus.OK, {"status": "ok"})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/api/resize":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return

        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length <= 0 or content_length > MAX_REQUEST_BYTES:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid or oversized request body"})
            return

        try:
            payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
            response = process_resize_payload(payload, output_dir=self.output_dir)
            self._send_json(HTTPStatus.OK, response)
        except (json.JSONDecodeError, ValueError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})


def create_server(host: str = "127.0.0.1", port: int = 8765, output_dir: Path | None = None) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer instance."""
    handler_cls = type(
        "ConfiguredResizerHandler",
        (ResizerRequestHandler,),
        {"output_dir": output_dir},
    )
    return ThreadingHTTPServer((host, port), handler_cls)


def main() -> None:
    """Start the local web UI server."""
    parser = argparse.ArgumentParser(description="Run the Image Resizer web frontend.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    args = parser.parse_args()

    server = create_server(host=args.host, port=args.port)
    print(f"🚀 Image Resizer web UI running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
