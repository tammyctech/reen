"""FastAPI entry point for the Reen API service on Vercel."""
from __future__ import annotations

import io
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import Response

from app import Handler, init_db


class RequestHandlerAdapter:
    """Small HTTP adapter that reuses the local API while it is migrated."""

    server_version = "ReenAPI/1.0"

    def __init__(self, request: Request, body: bytes):
        self.path = str(request.url)
        self.command = request.method
        self.headers = request.headers
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.directory = str(__import__("app").FRONTEND_DIR)
        self.status = 200
        self.response_headers: list[tuple[str, str]] = []

    def __getattr__(self, name: str) -> Any:
        # Bind the existing Handler methods to this request/response context.
        method = getattr(Handler, name, None)
        if callable(method):
            return method.__get__(self, type(self))
        raise AttributeError(name)

    def send_response(self, status: int, message: str | None = None) -> None:
        self.status = status

    def send_header(self, key: str, value: str) -> None:
        self.response_headers.append((key, value))

    def end_headers(self) -> None:
        pass

    def send_error(self, status: int, message: str | None = None, explain: str | None = None) -> None:
        self.send_json({"error": message or "Not found."}, status)

    def log_message(self, fmt: str, *args: Any) -> None:
        print("[reen] " + fmt % args)

    def __setattr__(self, name: str, value: Any) -> None:
        object.__setattr__(self, name, value)


app = FastAPI(title="Reen API", version="1.0.0")


@app.on_event("startup")
def initialize_database() -> None:
    # Local development uses SQLite; Vercel uses the configured managed database.
    import os
    if not os.environ.get("VERCEL") or os.environ.get("DATABASE_URL"):
        init_db()


@app.get("/api/health")
def health() -> dict[str, str]:
    import os
    if os.environ.get("VERCEL") and not os.environ.get("DATABASE_URL"):
        return {"status": "needs_configuration", "service": "reen-api", "detail": "DATABASE_URL is not configured."}
    return {"status": "ok", "service": "reen-api"}


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def dispatch(request: Request, path: str) -> Response:
    if not path.startswith("api/"):
        return Response(content=b"Not found", status_code=404, media_type="text/plain")

    import os
    if os.environ.get("VERCEL") and not os.environ.get("DATABASE_URL"):
        return Response(content='{"error":"Reen database is not configured. Add DATABASE_URL in Vercel."}', status_code=503, media_type="application/json")

    body = await request.body()
    context = RequestHandlerAdapter(request, body)
    try:
        # The Vercel Blob Python SDK reads the request-scoped OIDC token from
        # these headers; connected stores do not need a static read-write key.
        from vercel.headers import set_headers
        set_headers(request.headers)
        if request.method == "GET":
            Handler.do_GET(context)
        elif request.method == "POST":
            Handler.do_POST(context)
        else:
            return Response(content=b"Method not allowed", status_code=405)
    except RuntimeError as error:
        context.status = 503
        context.response_headers = [("Content-Type", "application/json; charset=utf-8")]
        context.wfile = io.BytesIO(("{\"error\":" + __import__("json").dumps(str(error)) + "}").encode())
    except Exception as error:
        print("[reen] API adapter error:", repr(error))
        context.status = 500
        context.response_headers = [("Content-Type", "application/json; charset=utf-8")]
        context.wfile = io.BytesIO(b'{"error":"Reen API request failed."}')

    headers = {}
    cookies = []
    for key, value in context.response_headers:
        if key.lower() == "set-cookie":
            cookies.append((key, value))
        else:
            headers[key] = value
    response = Response(content=context.wfile.getvalue(), status_code=context.status, headers=headers)
    for key, value in cookies:
        response.headers.append(key, value)
    return response
