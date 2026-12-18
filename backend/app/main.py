"""FastAPI application entry point for RepoGenius AI."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import api_router
from app.core.config import get_settings
from app.core.logging_config import configure_logging
from app.schemas.common import ErrorDetail, ErrorResponse

logger = logging.getLogger("repogenius.main")


def _http_error_code(status_code: int) -> str:
    if status_code == 400:
        return "bad_request"
    if status_code == 401:
        return "unauthorized"
    if status_code == 403:
        return "forbidden"
    if status_code == 404:
        return "not_found"
    if status_code == 405:
        return "method_not_allowed"
    if status_code == 503:
        return "service_unavailable"
    return "http_error"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize logging and emit startup/shutdown lifecycle logs."""
    settings = get_settings()
    configure_logging(settings.APP_ENV)
    logger.info(
        "Starting %s (env=%s, cors_origins=%s)",
        settings.APP_NAME,
        settings.APP_ENV,
        settings.CORS_ORIGINS,
    )
    yield
    logger.info("Shutting down %s", settings.APP_NAME)


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        detail_message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        payload = ErrorResponse(
            error=ErrorDetail(
                code=_http_error_code(exc.status_code),
                message=detail_message,
                status_code=exc.status_code,
                path=str(request.url.path),
            )
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        payload = ErrorResponse(
            error=ErrorDetail(
                code="validation_error",
                message="Request validation failed.",
                status_code=422,
                path=str(request.url.path),
            )
        )
        return JSONResponse(status_code=422, content=payload.model_dump())

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, _exc: Exception
    ) -> JSONResponse:
        logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
        payload = ErrorResponse(
            error=ErrorDetail(
                code="internal_server_error",
                message="An unexpected internal server error occurred.",
                status_code=500,
                path=str(request.url.path),
            )
        )
        return JSONResponse(status_code=500, content=payload.model_dump())


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    application = FastAPI(
        title=settings.APP_NAME,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    _register_exception_handlers(application)
    application.include_router(api_router, prefix="/api")
    return application


app = create_app()
