from fastapi import FastAPI

from app.app_settings import get_settings
from app.routers.connections import router as connections_router

settings = get_settings()
app = FastAPI(title=settings.app_name)
app.include_router(connections_router)


@app.get("/health")
def health():
    return {"status": "ok"}

