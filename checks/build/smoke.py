"""Read only bundled files through fresh loopback servers on temporary OS-selected ports."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import gzip
from http.client import HTTPConnection
import json
from pathlib import Path
import socket
import sys
from threading import Thread
from time import monotonic, sleep


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


@contextmanager
def local_server():
    from server.local import DemoServer

    with DemoServer(0) as server:
        if server.server_address[0] != "127.0.0.1":
            raise RuntimeError("loopback required")
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            worker.join(5)
            if worker.is_alive():
                raise RuntimeError("demo shutdown")


@contextmanager
def optional_server():
    import uvicorn
    from server.app import app

    config = uvicorn.Config(app, host="127.0.0.1", port=0, workers=1, proxy_headers=False,
                            access_log=False, server_header=False, log_level="error")
    engine = uvicorn.Server(config)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        worker = Thread(target=engine.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            stop = monotonic() + 10
            while not engine.started:
                if not worker.is_alive() or monotonic() >= stop:
                    raise RuntimeError("uvicorn startup")
                sleep(0.02)
            yield port
        finally:
            engine.should_exit = True
            worker.join(5)
            if worker.is_alive():
                raise RuntimeError("uvicorn shutdown")


def request(port, path, zipped=False):
    client = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        client.request("GET", path, headers={"Accept-Encoding": "gzip" if zipped else "identity"})
        response = client.getresponse()
        data = response.read()
        encoding = response.getheader("Content-Encoding")
        if response.status != 200 or (encoding == "gzip") != zipped:
            raise RuntimeError(f"{path} status={response.status} encoding={encoding}")
        return data, response.getheader("Content-Type", "")
    finally:
        client.close()


def probe(port, label):
    schema, mime = request(port, "/openapi.json")
    document = json.loads(schema)
    if not mime.startswith("application/json") or not document.get("paths"):
        raise RuntimeError("health check")
    compressed = 0
    for name in ("react", "react-dom"):
        for suffix, expected_type in ((".LICENSE.txt", "text/plain"), (".production.min.js", "text/javascript")):
            route = "/vendor/" + name + suffix
            raw = (ROOT / "web" / route[1:]).read_bytes()
            actual, mime = request(port, route)
            if raw != actual or not mime.startswith(expected_type):
                raise RuntimeError(route)
            if suffix.endswith(".js"):
                zipped, _ = request(port, route, zipped=True)
                if gzip.decompress(zipped) != raw:
                    raise RuntimeError("gzip " + route)
                compressed += len(zipped)
    print(f"PASS  {label}: schema, 4 vendor originals, 2 gzip responses ({compressed} bytes)")
    return document


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fastapi", action="store_true", help="also probe the installed Uvicorn adapter")
    args = cli.parse_args()
    with local_server() as port:
        reference = probe(port, "stdlib")
    if args.fastapi:
        with optional_server() as port:
            if probe(port, "FastAPI") != reference:
                raise RuntimeError("schema mismatch")
        print("PASS  adapters return equal OpenAPI documents")


if __name__ == "__main__":
    main()

