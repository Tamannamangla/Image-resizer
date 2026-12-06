"""Lightweight local web frontend and WSGI server for the batch image resizer."""

from __future__ import annotations

import argparse
import base64
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
from typing import Any, Callable, Iterable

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


def handle_request(
    method: str,
    path: str,
    body: bytes = b"",
    output_dir: Path | None = None,
) -> tuple[HTTPStatus, str, bytes]:
    """Route a GET/POST HTTP request and return (status, content_type, body_bytes)."""
    clean_path = path.split("?", 1)[0]

    if method == "GET" and clean_path in ("/", "/index.html", "/api/index", "/api/index.py"):
        return HTTPStatus.OK, "text/html; charset=utf-8", (WEB_DIR / "index.html").read_bytes()

    if method == "GET" and clean_path == "/api/health":
        return HTTPStatus.OK, "application/json; charset=utf-8", json.dumps({"status": "ok"}).encode("utf-8")

    if method == "POST" and clean_path in ("/api/resize", "/api/index", "/api/index.py"):
        if not body or len(body) > MAX_REQUEST_BYTES:
            err = json.dumps({"error": "Invalid or oversized request body"}).encode("utf-8")
            return HTTPStatus.BAD_REQUEST, "application/json; charset=utf-8", err
        try:
            payload = json.loads(body.decode("utf-8"))
            response = process_resize_payload(payload, output_dir=output_dir)
            return HTTPStatus.OK, "application/json; charset=utf-8", json.dumps(response).encode("utf-8")
        except (json.JSONDecodeError, ValueError) as exc:
            err = json.dumps({"error": str(exc)}).encode("utf-8")
            return HTTPStatus.BAD_REQUEST, "application/json; charset=utf-8", err

    not_found = json.dumps({"error": "Not found"}).encode("utf-8")
    return HTTPStatus.NOT_FOUND, "application/json; charset=utf-8", not_found


def wsgi_app(
    environ: dict[str, Any],
    start_response: Callable[[str, list[tuple[str, str]]], Any],
) -> Iterable[bytes]:
    """PEP 3333 WSGI entrypoint for Vercel, Gunicorn, Render, and Railway."""
    method = str(environ.get("REQUEST_METHOD", "GET")).upper()
    path = str(environ.get("PATH_INFO", "/"))
    raw_len = environ.get("CONTENT_LENGTH") or "0"
    content_length = int(raw_len) if str(raw_len).isdigit() else 0
    if content_length > MAX_REQUEST_BYTES:
        status = HTTPStatus.BAD_REQUEST
        content_type = "application/json; charset=utf-8"
        resp_body = json.dumps({"error": "Request body too large"}).encode("utf-8")
    else:
        body = environ["wsgi.input"].read(content_length) if content_length > 0 else b""
        status, content_type, resp_body = handle_request(method, path, body=body)

    start_response(
        f"{status.value} {status.phrase}",
        [("Content-Type", content_type), ("Content-Length", str(len(resp_body)))],
    )
    return [resp_body]


class ResizerRequestHandler(BaseHTTPRequestHandler):
    """HTTP handler serving the web UI and /api/resize endpoint."""

    output_dir: Path | None = None

    def log_message(self, format: str, *args: object) -> None:  # noqa: A003
        """Suppress noisy default HTTP access logs during tests."""

    def _write_response(self, status: HTTPStatus, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        status, content_type, body = handle_request("GET", self.path, output_dir=self.output_dir)
        self._write_response(status, content_type, body)

    def do_POST(self) -> None:  # noqa: N802
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length <= 0 or content_length > MAX_REQUEST_BYTES:
            err = json.dumps({"error": "Invalid or oversized request body"}).encode("utf-8")
            self._write_response(HTTPStatus.BAD_REQUEST, "application/json; charset=utf-8", err)
            return
        body = self.rfile.read(content_length)
        status, content_type, resp_body = handle_request("POST", self.path, body=body, output_dir=self.output_dir)
        self._write_response(status, content_type, resp_body)


def create_server(host: str = "127.0.0.1", port: int = 8765, output_dir: Path | None = None) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer instance."""
    handler_cls = type(
        "ConfiguredResizerHandler",
        (ResizerRequestHandler,),
        {"output_dir": output_dir},
    )
    return ThreadingHTTPServer((host, port), handler_cls)


def main() -> None:
    """Start the local or cloud-bound HTTP server."""
    default_host = os.environ.get("HOST") or ("0.0.0.0" if "PORT" in os.environ else "127.0.0.1")
    default_port = int(os.environ.get("PORT", "8765"))

    parser = argparse.ArgumentParser(description="Run the Image Resizer web frontend.")
    parser.add_argument("--host", default=default_host, help=f"Bind host (default: {default_host})")
    parser.add_argument("--port", type=int, default=default_port, help=f"Bind port (default: {default_port})")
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
