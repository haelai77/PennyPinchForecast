"""App entry point: `create_app()` wires routers, error handlers, log redaction and lifespan.

The lifespan creates the shared HTTP client and TrueLayer auth client, loads the forecast model and
starts the background sync, and closes it all at shutdown.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.access import require_access, require_own_site
from app.core.config import get_settings
from app.core.crypto import get_fernet
from app.core.db import dispose_engine, get_sessionmaker
from app.core.logging import redact_query_strings
from app.dependencies import build_truelayer_auth, get_trading212_client, new_http_client
from app.integrations.truelayer import TrueLayerError, TrueLayerUnavailable
from app.routers.accounts import router as accounts_router
from app.routers.chat import public_router as public_chat_router
from app.routers.chat import router as chat_router
from app.routers.connections import CALLBACK_PATH
from app.routers.connections import router as connections_router
from app.routers.forecast import router as forecast_router
from app.routers.goals import public_router as public_goals_router
from app.routers.goals import router as goals_router
from app.routers.portfolio import router as portfolio_router
from app.routers.preview import router as preview_router
from app.routers.reveal import router as reveal_router
from app.routers.session import public_router as public_session_router
from app.routers.session import router as session_router
from app.routers.summary import router as summary_router
from app.routers.sync import router as sync_router
from app.routers.transactions import router as transactions_router
from app.services.forecast import get_chronos
from app.services.schedule import sync_forever
from app.services.tokens import ReconnectRequired


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Check the encryption key, load the model, open the shared HTTP client and start the
    background sync if it's on; at shutdown stop it and close the client and the DB."""
    settings = get_settings()
    get_fernet()  # runs at start up: fail now if TOKEN_ENCRYPTION_KEY is missing or invalid
    get_chronos()  # kept in memory, so the first forecast is quick and the VM never looks idle
    # One HTTP connection pool for the whole app, shared by every TrueLayer client.
    async with new_http_client() as http:
        app.state.http = http
        app.state.truelayer_auth = build_truelayer_auth(http, settings)
        sync_task = None
        if settings.auto_sync:
            trading212 = get_trading212_client(http, settings)
            sync_task = asyncio.create_task(
                sync_forever(get_sessionmaker(), app.state.truelayer_auth, http, trading212)
            )
        yield
        if sync_task is not None:
            sync_task.cancel()
            await asyncio.gather(sync_task, return_exceptions=True)
    # Shutdown: the HTTP client is closed by `async with`; then close the database pool.
    await dispose_engine()


async def _reconnect_required(request: Request, exc: Exception) -> JSONResponse:
    """Answer 409 and tell the user to reconnect the bank."""
    return JSONResponse({"message": f"{exc} Reconnect the bank."}, status_code=409)


async def _truelayer_unavailable(request: Request, exc: Exception) -> JSONResponse:
    """Answer 503: TrueLayer or the bank could not be reached."""
    return JSONResponse({"message": "TrueLayer is unavailable. Try again later."}, status_code=503)


async def _truelayer_error(request: Request, exc: Exception) -> JSONResponse:
    """Answer 502: TrueLayer replied with something unexpected."""
    return JSONResponse(
        {"message": "TrueLayer returned an error. Try again later."}, status_code=502
    )


async def health() -> dict[str, str]:
    """Report that the app is up."""
    return {"status": "ok"}


def create_app() -> FastAPI:
    """Build the FastAPI app: routers, error handlers and log redaction.

    Everything with data is under /api: it needs a Cloudflare Access token and refuses requests
    from other websites' pages. /api/public holds what logged-out visitors may see, and /health
    stays open for Docker's health check.
    """
    settings = get_settings()
    logging.basicConfig()
    logging.getLogger("app").setLevel(logging.INFO)
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    # The page is served from another origin: let it, and nothing else, read the answers.
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.frontend_origins, allow_credentials=True
    )
    protected = APIRouter(
        prefix="/api", dependencies=[Depends(require_access), Depends(require_own_site)]
    )
    for router in (
        connections_router,
        sync_router,
        accounts_router,
        transactions_router,
        summary_router,
        forecast_router,
        portfolio_router,
        session_router,
        reveal_router,
        chat_router,
        goals_router,
    ):
        protected.include_router(router)
    app.include_router(protected)
    app.include_router(preview_router, prefix="/api/public")
    app.include_router(public_chat_router, prefix="/api/public")
    app.include_router(public_goals_router, prefix="/api/public")
    app.include_router(public_session_router, prefix="/api/public")
    app.add_api_route("/health", health, methods=["GET"])
    # Errors any endpoint can raise while using a bank connection.
    app.add_exception_handler(ReconnectRequired, _reconnect_required)
    app.add_exception_handler(TrueLayerUnavailable, _truelayer_unavailable)
    app.add_exception_handler(TrueLayerError, _truelayer_error)  # any other TrueLayer failure
    redact_query_strings(CALLBACK_PATH)
    return app


app = create_app()
