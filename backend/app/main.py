"""FastAPI application entry point."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, duplicates, health, reports, resources, media, situation, ai_admin
from app.core.config import settings
from app.db.base import Base
from app.db.session import engine
# Import models so SQLAlchemy registers their table metadata before create_all.
from app import models as _models  # noqa: F401


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.auto_create_tables and settings.environment == "development":
        Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Multimodal disaster report intake and resource coordination API.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(health.router, prefix="/health")
app.include_router(auth.router, prefix=settings.api_v1_prefix)
app.include_router(reports.router, prefix=settings.api_v1_prefix)
app.include_router(duplicates.router, prefix=settings.api_v1_prefix)
app.include_router(resources.router, prefix=settings.api_v1_prefix)
app.include_router(media.router, prefix=settings.api_v1_prefix)
app.include_router(situation.router, prefix=settings.api_v1_prefix)
app.include_router(ai_admin.router, prefix=settings.api_v1_prefix)


@app.get("/", tags=["root"])
def root():
    return {"name": settings.app_name, "version": settings.app_version, "docs": "/docs"}
