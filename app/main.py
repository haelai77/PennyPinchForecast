from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.app_settings import get_settings
from app.db import dispose_engine
from app.routers.connections import router as connections_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    yield # runs at start up 
    await dispose_engine() # runs at shutdown


settings = get_settings()
app = FastAPI(title=settings.app_name, lifespan=lifespan)
# Local single-process storage for this development step. (temp storage for app)
app.state.truelayer_oauth_attempts = {} # randome_state : expiry_time, the random state is the thing we pass to truelayer for it to verify
app.state.truelayer_tokens = None
app.include_router(connections_router)


@app.get("/health")
def health():
    return {"status": "ok"}

