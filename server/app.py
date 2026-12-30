"""Optional FastAPI adapter for the same local mock and packaged H5 assets."""
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from .contract import specification
from .store import Store, invalid
from .transport import (MAX_BYTES, ROUTES, WEB, Reply, bad_method, fail_closed,
                        json_reply, not_found, respond, too_large)


def _send(out: Reply, head: bool = False) -> Response:
    fields = {**out.headers, "Content-Length": str(len(out.body))}
    return Response(b"" if head else out.body, status_code=out.status, headers=fields)


def create_app(store: Store | None = None, web: Path = WEB) -> FastAPI:
    app = FastAPI(title="Stopbell / 风铃到站", version="1.0.0", docs_url=None,
                  redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.openapi = specification
    active = Store() if store is None else store

    async def endpoint(request: Request) -> Response:
        body = bytearray()
        async for chunk in request.stream():
            if len(chunk) + len(body) > MAX_BYTES:
                error = too_large()
                return _send(json_reply(error.body(), error.status))
            body.extend(chunk)
        result = respond(active, request.method, request.scope["path"],
                         list(request.headers.items()), bytes(body), web)
        return _send(result, request.method == "HEAD")

    for method, path, action, title, *_ in ROUTES:
        app.add_api_route(path, endpoint, methods=[method], name=action, summary=title,
                          operation_id=action)
    app.add_api_route("/openapi.json", endpoint, methods=["GET", "HEAD"],
                      name="offline-schema", include_in_schema=False)
    # The API namespace is reserved before static paths. An unknown API path
    # can never return the H5 shell. Both runners share MIME and cache rules.
    app.add_api_route("/{asset:path}", endpoint, include_in_schema=False, name="web",
                      methods=["GET", "HEAD", "POST", "PATCH", "DELETE", "OPTIONS", "PUT"])

    @app.exception_handler(HTTPException)
    async def errors(request: Request, exc: HTTPException) -> Response:
        error = bad_method() if exc.status_code == 405 else not_found()
        return _send(json_reply(error.body(), error.status))

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError) -> Response:
        error = invalid()
        return _send(json_reply(error.body(), error.status))

    @app.exception_handler(Exception)
    async def unavailable(request: Request, exc: Exception) -> Response:
        return _send(fail_closed())

    return app


app = create_app()
