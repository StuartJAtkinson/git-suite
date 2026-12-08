from contextlib import asynccontextmanager

from fastapi import FastAPI

from database import init_db
from routers import suite


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="git-suite API", version="0.2.0", lifespan=lifespan)
app.include_router(suite.router, prefix="/api", tags=["suite"])


@app.get("/health")
async def health():
    return {"status": "ok"}
