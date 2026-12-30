"""Offline local preview. Run from the project root using python -B -m server.local."""
import argparse
import os
import sys
from socketserver import TCPServer
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from .store import Problem, Store, invalid
from .transport import MAX_BYTES, WEB, Reply, bad_method, fail_closed, json_reply, respond, too_large


class Handler(BaseHTTPRequestHandler):
    server_version = "StopbellDemo"
    sys_version = ""
    timeout = 10

    def log_message(self, format, *args):
        # In particular, never log paths, headers or token-bearing requests.
        pass

    def send_error(self, code, message=None, explain=None):
        error = bad_method() if code == 501 else Problem(code, "BAD_REQUEST", "无法读取此请求。")
        self._write(json_reply(error.body(), error.status))

    def _write(self, reply: Reply):
        self.send_response(reply.status)
        for key, value in reply.headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(reply.body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if getattr(self, "command", None) != "HEAD":
            self.wfile.write(reply.body)
        self.close_connection = True

    def _read(self) -> Reply:
        if self.headers.get("Transfer-Encoding"):
            raise Problem(400, "LENGTH_REQUIRED", "演示仅支持已知长度的短 JSON 请求。")
        lengths = self.headers.get_all("Content-Length", ["0"])
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal():
            raise invalid()
        if len(lengths[0]) > 8 or int(lengths[0]) > MAX_BYTES:
            raise too_large()
        size = int(lengths[0])
        body = self.rfile.read(size)
        if len(body) != size:
            raise invalid()
        path = unquote(self.path.partition("?")[0])
        return respond(self.server.store, self.command, path, list(self.headers.items()),
                       body, self.server.web_root)

    def _handle(self):
        try:
            reply = self._read()
        except Problem as exc:
            reply = json_reply(exc.body(), exc.status)
        except ConnectionError:
            return
        except Exception:
            reply = fail_closed()
        try:
            self._write(reply)
        except (ConnectionError, TimeoutError):
            pass

    do_GET = do_HEAD = do_POST = do_PATCH = do_DELETE = do_PUT = do_OPTIONS = _handle


class DemoServer(ThreadingHTTPServer):
    """Fixed binding, one process with a shared in-memory store."""

    def __init__(self, port: int = 8765, *, store: Store | None = None, web: Path = WEB,
                 container: bool = False):
        self.store = store if store is not None else Store()
        self.web_root = web
        super().__init__((binding(container), port), Handler)

    def server_bind(self):
        # Avoid the reverse DNS lookup performed by HTTPServer.server_bind.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def binding(container: bool) -> str:
    if not container:
        return "127.0.0.1"
    if sys.platform != "linux" or not (Path("/.dockerenv").is_file()
                                        or os.environ.get("STOPBELL_CONTAINER") == "1"):
        raise ValueError("--container requires the prepared Linux container environment")
    return "0.0.0.0"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--container", action="store_true",
                     help="Linux container only. Publish exclusively on 127.0.0.1.")
    args = cli.parse_args()
    if args.port not in range(1, 65536):
        cli.error("port must be between 1 and 65535")
    try:
        binding(args.container)
    except ValueError as problem:
        cli.error(str(problem))
    with DemoServer(args.port, container=args.container) as server:
        print(f"Stopbell synthetic preview http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
