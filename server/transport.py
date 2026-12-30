"""Shared HTTP adaptation. No socket operations or framework imports."""
from dataclasses import dataclass
import gzip
import json
from pathlib import Path
import re

from .store import Problem, Store, invalid


WEB = Path(__file__).resolve().parents[1] / "web"
MAX_BYTES = 4096
BASE = "/api/v1/agent/sessions"
AUTH = "请使用当前演示会话。"
ROUTES = (
    ("POST", BASE, "open", "同意并建立会话", "Consent", "Session"),
    ("GET", BASE + "/{id}", "read", "恢复当前进度", None, "Snapshot"),
    ("POST", BASE + "/{id}/messages", "message", "提交选项、查阅政策或切换人工演示", "Message", "Snapshot"),
    ("PATCH", BASE + "/{id}/candidate", "correct", "更正一项已填写信息", "Correction", "Snapshot"),
    ("POST", BASE + "/{id}/booking", "reserve", "预约或改约", "Reservation", "Snapshot"),
    ("DELETE", BASE + "/{id}/booking", "cancel", "取消预约", None, "Snapshot"),
    ("GET", BASE + "/{id}/export", "export", "取得本人合成资料副本", None, "Export"),
    ("DELETE", BASE + "/{id}", "delete", "撤回、删除会话并释放预约", None, "Deleted"),
)
MATCHERS = [(method, re.compile(pattern.replace("{id}", r"(?P<sid>[^/]{1,100})")), action)
            for method, pattern, action, *_ in ROUTES]
MIME = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".json": "application/json", ".webmanifest": "application/manifest+json",
    ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".webp": "image/webp", ".avif": "image/avif",
    ".ico": "image/x-icon", ".woff": "font/woff", ".woff2": "font/woff2",
    ".ttf": "font/ttf", ".txt": "text/plain; charset=utf-8",
}


@dataclass(frozen=True)
class Reply:
    status: int
    body: bytes
    headers: dict[str, str]


def headers(mime: str, cache: str) -> dict[str, str]:
    return {"Content-Type": mime, "Cache-Control": cache,
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}


def json_reply(value: dict, status: int = 200) -> Reply:
    fields = headers("application/json; charset=utf-8", "no-store")
    if status == 401:
        fields["WWW-Authenticate"] = "Bearer"
    return Reply(status, json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(), fields)


def not_found() -> Problem:
    return Problem(404, "NOT_FOUND", "找不到该演示资源。")


def bad_method() -> Problem:
    return Problem(405, "METHOD_NOT_ALLOWED", "不支持此操作方式。")


def too_large() -> Problem:
    return Problem(413, "BODY_TOO_LARGE", "请求内容过长，请使用演示选项。")


def fail_closed() -> Reply:
    return json_reply({"code": "INTERNAL_ERROR", "message": "演示暂不可用，请稍后重试。"}, 500)


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise invalid()
        obj[key] = value
    return obj


def _bad_number(_):
    raise invalid()


def parse_payload(body: bytes, content_type: str) -> dict:
    if not body:
        return {}
    if content_type.split(";", 1)[0].strip().lower() != "application/json":
        raise Problem(415, "JSON_REQUIRED", "请使用 JSON 格式。")
    try:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_bad_number)
    except (ValueError, RecursionError):
        raise Problem(400, "INVALID_JSON", "请求内容无法解析。") from None
    if not isinstance(data, dict):
        raise invalid()
    return data


def _token(value: str) -> str:
    parts = value.split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].isascii():
        raise Problem(401, "TOKEN_REQUIRED", AUTH)
    return parts[1]


def _asset(web: Path, path: str, encoding: str) -> Reply:
    name = "index.html" if path == "/" else path.removeprefix("/")
    if not name or any(c in name for c in ("\\", ":", "\x00")):
        raise not_found()
    if any(not part or part.startswith(".") for part in name.split("/")):
        raise not_found()
    try:
        target = (web / name).resolve()
        if not target.is_relative_to(web.resolve()) or not target.is_file():
            raise not_found()
        suffix = target.suffix.lower()
        if suffix not in MIME:
            raise not_found()
        data = target.read_bytes()
    except (OSError, ValueError, RuntimeError):
        raise not_found() from None
    fields = headers(MIME[suffix], "no-cache")
    if name == "sw.js":
        fields["Service-Worker-Allowed"] = "/"
    if len(data) > 1024 and suffix in (".js", ".mjs", ".html", ".css", ".svg", ".json"):
        fields["Vary"] = "Accept-Encoding"
        if "gzip" in {v.strip().lower() for v in encoding.split(",")}:
            data = gzip.compress(data, compresslevel=5, mtime=0)
            fields["Content-Encoding"] = "gzip"
    return Reply(200, data, fields)


def _api(store: Store, method: str, path: str, request: dict, body: bytes) -> Reply:
    recognized = False
    for allowed, regex, action in MATCHERS:
        match = regex.fullmatch(path)
        if not match:
            continue
        recognized = True
        if allowed != method:
            continue
        sid = match.groupdict().get("sid", "")
        token = None if action == "open" else _token(request.get("authorization", ""))
        data = parse_payload(body, request.get("content-type", ""))
        value = store.execute(action, data, sid=sid, token=token, key=request.get("idempotency-key"))
        return json_reply(value)
    raise bad_method() if recognized else not_found()


def respond(store: Store, method: str, path: str, header_pairs: list[tuple[str, str]],
            body: bytes, web: Path = WEB) -> Reply:
    """Accept a decoded path without a query string. No request data is logged."""
    try:
        if len(body) > MAX_BYTES:
            raise too_large()
        request = {}
        for name, value in header_pairs:
            key = name.lower()
            if key in ("authorization", "idempotency-key", "content-type") and key in request:
                raise invalid()
            request[key] = value
        if path == "/api" or path.startswith("/api/"):
            return _api(store, method, path, request, body)
        if method not in ("GET", "HEAD"):
            raise bad_method()
        if path == "/openapi.json":
            from .contract import specification
            return json_reply(specification())
        return _asset(web, path, request.get("accept-encoding", ""))
    except Problem as problem:
        return json_reply(problem.body(), problem.status)
