from fastapi import FastAPI

from app.app_settings import get_settings
from app.routers.connections import router as connections_router

settings = get_settings()
app = FastAPI(title=settings.app_name)
# Local single-process storage for this development step. (temp storage for app)
app.state.truelayer_oauth_attempts = {} # randome_state : expiry_time, the random state is the thing we pass to truelayer for it to verify
app.state.truelayer_tokens = None
app.include_router(connections_router)


@app.get("/health")
def health():
    return {"status": "ok"}

