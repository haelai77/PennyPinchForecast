"""App entry point: `create_app()` wires routers, error handlers, log redaction and lifespan."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.crypto import get_fernet
from app.core.db import dispose_engine
from app.core.logging import redact_query_strings
from app.integrations.truelayer import TrueLayerError, TrueLayerUnavailable
from app.routers.connections import CALLBACK_PATH
from app.routers.connections import router as connections_router
from app.services.tokens import ReconnectRequired


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    get_fernet()  # runs at start up: fail now if TOKEN_ENCRYPTION_KEY is missing or invalid
    yield
    await dispose_engine()  # runs at shutdown


async def _reconnect_required(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"message": f"{exc} Reconnect the bank."}, status_code=409)


async def _truelayer_unavailable(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"message": "TrueLayer is unavailable. Try again later."}, status_code=503)


async def _truelayer_error(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        {"message": "TrueLayer returned an error. Try again later."}, status_code=502
    )


async def health() -> dict[str, str]:
    return {"status": "ok"}


def create_app() -> FastAPI:
    """Build the FastAPI app: routers, error handlers and log redaction."""
    settings = get_settings()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.include_router(connections_router)
    app.add_api_route("/health", health, methods=["GET"])
    # Errors any endpoint can raise while using a bank connection.
    app.add_exception_handler(ReconnectRequired, _reconnect_required)
    app.add_exception_handler(TrueLayerUnavailable, _truelayer_unavailable)
    app.add_exception_handler(TrueLayerError, _truelayer_error)  # any other TrueLayer failure
    redact_query_strings(CALLBACK_PATH)
    return app


app = create_app()
