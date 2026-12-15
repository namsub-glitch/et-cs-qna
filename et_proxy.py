#!/usr/bin/env python3
"""판매자문의 조회/답변 개발 페이지 로컬 서버.

- GET  /            : index.html 제공 (http://localhost:8787)
- POST /proxy/<path>: Authorization 헤더를 그대로 ESM API(X-Api-Base)로 중계
  * 브라우저에서 sa-sandbox.esmplus.com 으로 직접 호출하면 CORS에 막히므로 로컬에서 중계한다.
  * 시크릿키/토큰은 로그에 남기지 않는다.
"""
import os
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HOST = "127.0.0.1"
PORT = int(os.environ.get("PORT", "8787"))
ROOT = Path(__file__).resolve().parent
TIMEOUT_SEC = 30
MAX_BODY = 1024 * 1024
ALLOWED_HOSTS = {"esmplus.com", "sa.esmplus.com", "sa2.esmplus.com", "sa-sandbox.esmplus.com"}


def is_allowed_base(api_base: str) -> bool:
    parts = urlsplit(api_base)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        return False
    return host in ALLOWED_HOSTS or host.endswith(".esmplus.com")


class Handler(BaseHTTPRequestHandler):
    server_version = "et_proxy/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: dict) -> None:
        import json

        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            try:
                body = (ROOT / "index.html").read_bytes()
            except OSError:
                self._json(404, {"error": "index_not_found"})
                return
            self._send(200, body, "text/html; charset=utf-8")
            return
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        self._json(404, {"error": "not_found"})

    def do_POST(self):
        if not self.path.startswith("/proxy/"):
            self._json(404, {"error": "not_found"})
            return

        api_base = (self.headers.get("X-Api-Base") or "").strip().rstrip("/")
        if not is_allowed_base(api_base):
            self._json(400, {"error": "invalid_api_base", "message": "API 주소는 https://*.esmplus.com 형식이어야 합니다."})
            return

        upstream_path = self.path[len("/proxy"):]
        if not upstream_path.startswith("/") or ".." in upstream_path:
            self._json(400, {"error": "invalid_path"})
            return

        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY:
            self._json(413, {"error": "body_too_large"})
            return
        body = self.rfile.read(length) if length > 0 else b""

        headers = {
            "Content-Type": self.headers.get("Content-Type", "application/json"),
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        }
        auth = self.headers.get("Authorization")
        if auth:
            headers["Authorization"] = auth

        request = urllib.request.Request(api_base + upstream_path, data=body, headers=headers, method="POST")
        started = time.time()
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SEC) as response:
                status = response.status
                data = response.read()
                content_type = response.headers.get("Content-Type", "application/json; charset=utf-8")
        except urllib.error.HTTPError as error:
            status = error.code
            data = error.read()
            content_type = (error.headers.get("Content-Type") if error.headers else None) or "application/json; charset=utf-8"
        except Exception as error:  # noqa: BLE001 - 네트워크 오류를 화면에 그대로 전달
            print(f"[proxy] POST {upstream_path} -> 502 ({int((time.time() - started) * 1000)}ms) {type(error).__name__}")
            self._json(502, {"error": "upstream_unreachable", "message": f"{type(error).__name__}: {error}"})
            return

        print(f"[proxy] POST {upstream_path} -> {status} ({int((time.time() - started) * 1000)}ms)")
        self._send(status, data, content_type)


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"et_proxy 실행 중: http://localhost:{PORT}")
    print("종료: Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
