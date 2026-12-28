#!/usr/bin/env python3
"""《驾驭 Agent》临时预览服务：静态托管 gitbook/_book，带 Basic Auth。
用法: preview-server.py [port]  (默认 4180)
密码从环境变量 PREVIEW_PASS 读取，未设置则拒绝启动。
"""
import base64
import os
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gitbook", "_book")
USER = "zing"
PASS = os.environ.get("PREVIEW_PASS", "")


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if not self._authed():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="agent-book preview"')
            self.end_headers()
            self.wfile.write(b"auth required")
            return
        super().do_GET()

    def _authed(self):
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            decoded = base64.b64decode(header[6:]).decode("utf-8")
        except Exception:
            return False
        return decoded == f"{USER}:{PASS}"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    if not PASS:
        sys.exit("PREVIEW_PASS not set")
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 4180
    handler = partial(Handler, directory=ROOT)
    server = ThreadingHTTPServer(("0.0.0.0", port), handler)
    print(f"serving {ROOT} on 0.0.0.0:{port}", flush=True)
    server.serve_forever()
