import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from .api import emails, outlook, settings, sheets
from .config import VERSION, Config
from .context import AppContext
from .security.access import AccessControl
from .utils.errors import AppError

logger = logging.getLogger("bmm")

# Message frames inherit this policy, so it has to allow remote pictures. Each frame
# adds its own stricter one, which blocks them until the reader asks for pictures.
PAGE_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https: http:; "
    "font-src 'self' data:; connect-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _validation_message(error: RequestValidationError) -> str:
    first = error.errors()[0]
    message = first["msg"].removeprefix("Value error, ")
    field = next((str(part) for part in reversed(first["loc"]) if isinstance(part, str) and part != "body"), "")
    if first["type"] == "value_error" or not field:
        return message
    return f"{field.replace('_', ' ').capitalize()}: {message[0].lower()}{message[1:]}."


def create_app(config: Config) -> FastAPI:
    context = AppContext(config)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        context.start()
        yield
        context.close()

    app = FastAPI(title="Bulk Mail Messenger", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.context = context
    app.add_middleware(AccessControl, config=config)

    @app.exception_handler(AppError)
    async def app_error(_: Request, error: AppError) -> JSONResponse:
        return _error(error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(_: Request, error: RequestValidationError) -> JSONResponse:
        return _error(422, "invalid_request", _validation_message(error))

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        return _error(error.status_code, "http_error", str(error.detail))

    @app.exception_handler(Exception)
    async def unexpected(_: Request, error: Exception) -> JSONResponse:
        logger.error("Unexpected error", exc_info=error)
        return _error(500, "internal_error", "Something went wrong inside the app. The details are in its log.")

    @app.get("/api/health")
    def health() -> dict:
        context.db.one("SELECT 1")
        return {"status": "ok", "version": VERSION}

    app.include_router(settings.router)
    app.include_router(outlook.router)
    app.include_router(sheets.router)
    app.include_router(emails.router)

    if config.static_dir:

        @app.middleware("http")
        async def page_policy(request: Request, call_next):
            response = await call_next(request)
            if not request.url.path.startswith("/api"):
                response.headers["Content-Security-Policy"] = PAGE_POLICY
                response.headers["X-Content-Type-Options"] = "nosniff"
            return response

        app.mount("/", StaticFiles(directory=config.static_dir, html=True))
    return app
