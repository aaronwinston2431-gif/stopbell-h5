"""Optional real TCP run of the shared transport checks under Uvicorn."""
from http.client import HTTPConnection
import socket
from threading import Thread
from time import monotonic
import unittest

import uvicorn

from server.app import create_app
from test_http import Checks


class UvicornTests(Checks, unittest.TestCase):
    @classmethod
    def initialize(cls):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cls.addClassCleanup(listener.close)
        listener.bind(("127.0.0.1", 0))
        cls.host, cls.port = listener.getsockname()
        config = uvicorn.Config(create_app(store=cls.store, web=cls.web),
                                host=cls.host, port=cls.port, workers=1, access_log=False,
                                log_config=None, log_level="error", loop="asyncio", ws="none",
                                lifespan="off", http="h11")
        cls.service = uvicorn.Server(config)
        cls.thread = Thread(target=cls.service.run, kwargs={"sockets": [listener]}, daemon=True)
        cls.thread.start()
        cls.addClassCleanup(cls.stop_service)
        deadline = monotonic() + 8
        while not cls.service.started:
            if not cls.thread.is_alive() or monotonic() > deadline:
                raise RuntimeError("Uvicorn did not start on loopback")
            cls.thread.join(timeout=0.01)

    @classmethod
    def stop_service(cls):
        cls.service.should_exit = True
        cls.thread.join(timeout=8)
        if cls.thread.is_alive():
            raise RuntimeError("Uvicorn did not shut down cleanly")

    def request(self, method, path, headers, body):
        conn = HTTPConnection(self.host, self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
