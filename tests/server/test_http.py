"""The same contract checks over loopback HTTP and the optional FastAPI ASGI app."""
import asyncio
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
import gzip
from http.client import HTTPConnection
from importlib.util import find_spec
import io
import json
import os
from pathlib import Path
import re
import socket
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from uuid import UUID

from server.contract import specification
from server.local import DemoServer, binding
from server.store import Store


HERE = Path(__file__).resolve().parent
API = "/api/v1/agent/sessions"
SAMPLES = ["1998-06", "晴湾街道", "全职", "有车", "明天", "第一次", "已持有"]
REQUIRED = os.environ.get("STOPBELL_REQUIRE_FASTAPI") == "1"
WITH_FASTAPI = find_spec("fastapi") is not None
if REQUIRED and not WITH_FASTAPI:
    raise RuntimeError("FastAPI required for the selected validation profile")


def consent():
    return {"source_channel": "poster-e2e", "consent_version": "demo-1", "consent": True,
            "consent_at": datetime.now(UTC).isoformat(timespec="milliseconds")}


def verify(value, spec, schemas, key="response"):
    """Validate the schema vocabulary used by this project, with no external validator."""
    if "$ref" in spec:
        return verify(value, schemas[spec["$ref"].rsplit("/", 1)[-1]], schemas, key)
    for selector in ("anyOf", "oneOf"):
        if selector in spec:
            matches = 0
            for option in spec[selector]:
                try:
                    verify(value, option, schemas, key)
                except (AssertionError, ValueError):
                    continue
                matches += 1
            if matches < 1 or (selector == "oneOf" and matches != 1):
                raise AssertionError(key + " invalid union")
            return
    types = {"object": (dict,), "array": (list,), "string": (str,), "boolean": (bool,),
             "number": (int, float), "integer": (int,), "null": (type(None),)}
    if type(value) not in types[spec["type"]]:
        raise AssertionError(key + " invalid type")
    if "enum" in spec and value not in spec["enum"]:
        raise AssertionError(key + " invalid choice")
    if "const" in spec and value != spec["const"]:
        raise AssertionError(key + " invalid constant")
    if isinstance(value, dict):
        props = spec["properties"]
        if set(value) - set(props) or set(spec.get("required", ())) - set(value):
            raise AssertionError(key + " property mismatch")
        for field, datum in value.items():
            verify(datum, props[field], schemas, key + "." + field)
    if isinstance(value, list):
        for datum in value:
            verify(datum, spec["items"], schemas, key + "[]")
    if isinstance(value, str):
        if "pattern" in spec and not re.fullmatch(spec["pattern"], value):
            raise AssertionError(key + " pattern mismatch")
        if spec.get("format") == "uuid":
            UUID(value)
        if spec.get("format") == "date-time" and datetime.fromisoformat(value).tzinfo is None:
            raise AssertionError(key + " offset missing")
        if not spec.get("minLength", 0) <= len(value) <= spec.get("maxLength", 10**6):
            raise AssertionError(key + " invalid length")
    if type(value) in (int, float):
        if value < spec.get("minimum", value) or value > spec.get("maximum", value):
            raise AssertionError(key + " invalid numeric range")


class Checks:
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory(prefix="web-case-", dir=HERE)
        cls.addClassCleanup(cls.temp.cleanup)
        cls.web = Path(cls.temp.name)
        (cls.web / "index.html").write_text("<main>synthetic</main>", encoding="utf-8")
        (cls.web / "sw.js").write_text("// cache test", encoding="utf-8")
        (cls.web / "icon.svg").write_text("<svg/>", encoding="utf-8")
        (cls.web / "bundle.js").write_text("// sample\n" * 300, encoding="utf-8")
        (cls.web / ".hidden.txt").write_text("never serve", encoding="utf-8")
        cls.store = Store()
        cls.schemas = specification()["components"]["schemas"]
        cls.initialize()

    def api(self, method, path, body=None, *, token=None, key=None,
            status=200, schema="Snapshot", mime="application/json"):
        headers = {}
        payload = b""
        if body is not None:
            headers["Content-Type"] = mime
            payload = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        if token:
            headers["Authorization"] = "Bearer " + token
        if key:
            headers["Idempotency-Key"] = key
        actual, fields, raw = self.request(method, path, headers, payload)
        self.assertEqual(actual, status)
        self.assertIn("application/json", fields["content-type"])
        self.assertEqual(fields["cache-control"], "no-store")
        parsed = json.loads(raw)
        if status >= 400:
            self.assertEqual(set(parsed), {"code", "message"})
            schema = "Error"
        verify(parsed, self.schemas[schema], self.schemas)
        if token:
            self.assertFalse(token.encode() in raw)
        return parsed

    def open_session(self):
        response = self.api("POST", API, consent(), schema="Session")
        return API + "/" + response["session_id"], response["session_token"]

    def test_published_openapi_covers_actual_operations(self):
        status, fields, raw = self.request("GET", "/openapi.json", {}, b"")
        self.assertEqual(status, 200)
        self.assertIn("application/json", fields["content-type"])
        schema = json.loads(raw)
        exported = HERE.parents[1] / "docs" / "api" / "openapi.json"
        self.assertEqual(schema, json.loads(exported.read_text(encoding="utf-8")))
        self.assertEqual(schema["openapi"], "3.1.0")
        manual = (exported.parent / "policy-manual.md").read_text(encoding="utf-8")
        path, token = self.open_session()
        for topic in ("政策", "装备", "押金", "薪资", "保险"):
            card = self.api("POST", path + "/messages", {"text": topic}, token=token)["policy"]
            self.assertIn(card["source"].split(" · ")[1] + " · " + card["title"], manual)
            self.assertIn(card["body"], manual)
            self.assertIn(card["disclaimer"], manual)
        self.api("DELETE", path, token=token, schema="Deleted")
        paths = {
            API: {"post"}, API + "/{id}": {"get", "delete"},
            API + "/{id}/messages": {"post"}, API + "/{id}/candidate": {"patch"},
            API + "/{id}/booking": {"post", "delete"}, API + "/{id}/export": {"get"},
        }
        self.assertEqual({k: set(v) for k, v in schema["paths"].items()}, paths)
        for route in schema["paths"].values():
            for method, op in route.items():
                self.assertEqual(op["security"], [] if op["operationId"] == "open"
                                 else [{"SessionToken": []}])
                names = {p["name"] for p in op["parameters"]}
                self.assertEqual("Idempotency-Key" in names, method != "get")
                for code, response in op["responses"].items():
                    if code != "200":
                        self.assertEqual(response["content"]["application/json"]["schema"],
                                         {"$ref": "#/components/schemas/Error"})

    def test_full_session_with_retry_correction_reservation_and_withdrawal(self):
        opening = consent()
        create = self.api("POST", API, opening, key="flow-open", schema="Session")
        retry = self.api("POST", API, opening, key="flow-open", schema="Session")
        self.assertTrue(retry == create)
        path, token = API + "/" + create["session_id"], create["session_token"]
        state = self.api("GET", path, token=token)
        self.assertEqual(state["progress"]["done"], 0)
        for i, answer in enumerate(SAMPLES):
            answer_data = {"text": answer}
            options = {"token": token, "key": f"answer-{i}"}
            result = self.api("POST", path + "/messages", answer_data, **options)
            self.assertEqual(result["progress"]["done"], i + 1)
            self.assertEqual(result, self.api("POST", path + "/messages", answer_data, **options))
        self.assertEqual(result["actions"], ["show_stations"])
        policy = self.api("POST", path + "/messages", {"text": "政策"}, token=token)
        self.assertTrue(policy["policy"]["source"] and policy["policy"]["disclaimer"])
        self.assertEqual(policy["progress"]["done"], 7)
        changed = self.api("PATCH", path + "/candidate",
                           {"field": "job_type", "value": "兼职"}, token=token)
        self.assertEqual(changed["candidate"]["job_type"], "parttime")
        for station in changed["stations"][:2]:
            request = {"station_id": station["id"], "slot_start": station["slots"][0]}
            result = self.api("POST", path + "/booking", request, token=token)
            self.assertEqual(result["booking"]["slot_start"], request["slot_start"])
            self.assertEqual(result["actions"], ["booking_confirmed"])
        exported = self.api("GET", path + "/export", token=token, schema="Export")
        self.assertEqual(exported["consent_at"], opening["consent_at"])
        self.assertEqual(exported["booking"], result["booking"])
        self.assertIsNone(self.api("DELETE", path + "/booking", token=token)["booking"])
        self.api("DELETE", path, token=token, key="erase", schema="Deleted")
        self.api("GET", path, token=token, status=404)
        self.api("GET", path + "/export", token=token, status=404)
        self.api("POST", API, opening, key="flow-open", status=404)

    def test_body_auth_and_method_errors_share_one_shape(self):
        first, token = self.open_session()
        other, other_token = self.open_session()
        self.api("GET", first, status=401)
        self.api("GET", first, token=other_token, status=403)
        self.api("DELETE", other, token=token, status=403)
        self.api("GET", API, status=405)
        self.api("GET", "/api/v1/unknown", status=404)
        self.api("POST", API, {**consent(), "consent": False}, status=422)
        self.api("POST", API, {**consent(), "consent_at": "wrong"}, status=422)
        self.api("POST", API, b"{", status=400)
        self.api("POST", API, b'{"consent":true,"consent":false}', status=422)
        self.api("POST", API, b'{"consent":NaN}', status=422)
        self.api("POST", API, b"{}", mime="text/plain", status=415)
        self.api("POST", API, b"x" * 4097, status=413)
        self.api("POST", first + "/messages", {"text": SAMPLES[0]}, token=token, key="first")
        self.api("POST", first + "/messages", {"text": SAMPLES[1]},
                 token=token, key="first", status=409)
        self.assertEqual(self.api("GET", first, token=token)["progress"]["done"], 1)

    def test_offline_assets_have_expected_mime_and_no_directory_listing(self):
        for path, kind in [("/", "text/html"), ("/sw.js", "javascript"), ("/icon.svg", "image/svg+xml")]:
            status, fields, _ = self.request("GET", path, {}, b"")
            self.assertEqual(status, 200)
            self.assertIn(kind, fields["content-type"])
            self.assertEqual(fields["x-content-type-options"], "nosniff")
            if path == "/sw.js":
                self.assertEqual(fields["service-worker-allowed"], "/")
        _, fields, body = self.request("GET", "/bundle.js", {"Accept-Encoding": "gzip"}, b"")
        self.assertEqual(fields["content-encoding"], "gzip")
        self.assertEqual(gzip.decompress(body), (self.web / "bundle.js").read_bytes())
        for path in ("/.hidden.txt", "/unknown", "/docs", "/redoc", "/server/store.py"):
            self.api("GET", path, status=404)

    def test_only_local_socket_use_and_no_auth_output(self):
        log = io.StringIO()
        original = socket.socket.connect
        routes = []

        def guard(sock, address):
            if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1"):
                raise AssertionError("unexpected nonlocal connect")
            routes.append(address[0])
            return original(sock, address)

        with patch.object(socket.socket, "connect", guard), redirect_stdout(log), redirect_stderr(log):
            path, token = self.open_session()
            self.api("GET", path, token=token)
            self.api("POST", path + "/messages", {"text": "薪资"}, token=token)
            self.api("DELETE", path, token=token, schema="Deleted")
        self.assertFalse(token in log.getvalue())
        self.assertFalse("Bearer " in log.getvalue())
        self.assertTrue(all(host in ("127.0.0.1", "::1") for host in routes))


class LoopbackTests(Checks, unittest.TestCase):
    @classmethod
    def initialize(cls):
        cls.httpd = DemoServer(0, web=cls.web, store=cls.store)
        cls.thread = Thread(target=cls.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        cls.thread.start()
        cls.addClassCleanup(cls.thread.join, 3)
        cls.addClassCleanup(cls.httpd.server_close)
        cls.addClassCleanup(cls.httpd.shutdown)

    def request(self, method, path, headers, body):
        conn = HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
        finally:
            conn.close()

    def test_binding_is_explicit(self):
        self.assertEqual(binding(False), "127.0.0.1")
        self.assertEqual(self.httpd.server_address[0], "127.0.0.1")
        with patch("server.local.sys.platform", "win32"):
            with self.assertRaises(ValueError):
                binding(True)


if WITH_FASTAPI:
    from server.app import create_app

    class FastAPIContractTests(Checks, unittest.TestCase):
        @classmethod
        def initialize(cls):
            cls.app = create_app(store=cls.store, web=cls.web)

        def request(self, method, path, headers, body):
            return asyncio.run(self.run_asgi(method, path, headers, body))

        async def run_asgi(self, method, path, headers, body):
            packets = []

            async def receive():
                return {"type": "http.request", "body": body, "more_body": False}

            async def send(event):
                packets.append(event)

            scope = {
                "type": "http", "http_version": "1.1", "asgi": {"version": "3.0"},
                "scheme": "http", "method": method, "path": path, "raw_path": path.encode(),
                "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
                "query_string": b"", "server": ("127.0.0.1", 8765), "client": ("127.0.0.1", 54321),
            }
            await self.app(scope, receive, send)
            metadata = packets[0]
            fields = {k.decode(): v.decode() for k, v in metadata["headers"]}
            return metadata["status"], fields, b"".join(p["body"] for p in packets[1:])

        def test_adapter_uses_real_fastapi_routes(self):
            self.assertEqual(self.app.openapi(), specification())
            self.assertIsNone(self.app.docs_url)
            self.assertIsNone(self.app.redoc_url)
            actual = {(route.path, method.lower()) for route in self.app.routes
                      if route.path.startswith("/api/") for method in route.methods}
            documented = {(path, method) for path, methods in specification()["paths"].items()
                          for method in methods}
            self.assertEqual(actual, documented)


if __name__ == "__main__":
    unittest.main()
