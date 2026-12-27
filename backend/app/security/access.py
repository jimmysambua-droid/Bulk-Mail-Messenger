"""Protects the local API from other programs' web pages and unauthorised callers."""

import hmac

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from ..config import Config

TOKEN_HEADER = "x-bmm-token"
PUBLIC_PATHS = {"/api/health"}


class AccessControl:
    """Every /api call needs the token, and browser calls must come from the app's own page.

    The token is added by Vite's proxy or by Electron, never by page code. The origin
    check matters because that proxy would otherwise add it for any website's request.
    """

    def __init__(self, app: ASGIApp, config: Config):
        self._app = app
        self._token = config.api_token.encode()
        own = {f"http://{host}:{config.port}" for host in ("127.0.0.1", "localhost")}
        self._origins = own | config.allowed_origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith("/api") and scope["path"] not in PUBLIC_PATHS:
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            if origin is not None and origin not in self._origins and not self._is_message_image(scope, origin):
                return await self._refuse(403, "This page isn't allowed to use the API.", scope, receive, send)
            if not hmac.compare_digest(headers.get(TOKEN_HEADER, "").encode(), self._token):
                return await self._refuse(401, "Missing or wrong API token.", scope, receive, send)
        await self._app(scope, receive, send)

    @staticmethod
    def _is_message_image(scope: Scope, origin: str) -> bool:
        # Pictures inside a message load from its sandboxed frame, whose origin is "null".
        return origin == "null" and scope["method"] == "GET" and "/attachments/" in scope["path"]

    @staticmethod
    async def _refuse(status: int, message: str, scope: Scope, receive: Receive, send: Send) -> None:
        body = {"error": {"code": "forbidden", "message": message}}
        await JSONResponse(body, status_code=status)(scope, receive, send)
