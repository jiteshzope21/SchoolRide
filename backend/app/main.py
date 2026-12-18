from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.core.logging import logger, setup_logging
from app.database.indexes import ensure_indexes
from app.database.mongodb import close_mongo_connection, connect_to_mongo, get_database
from app.integrations.cache.redis_client import cache_service
from app.services.scheduler_service import start_scheduler, stop_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings.APP_ENV)
    logger.info("Starting %s backend in %s mode...", settings.APP_NAME, settings.APP_ENV)

    await connect_to_mongo()
    await ensure_indexes(get_database())
    await cache_service.connect()
    start_scheduler()

    yield

    await stop_scheduler()
    await cache_service.close()
    await close_mongo_connection()
    logger.info("%s backend shutdown complete.", settings.APP_NAME)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=f"{settings.APP_NAME} API",
        version="1.0.0",
        description="SchoolRide Intelligent School Transportation Management Platform — Phase 1 API",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(AppException)
    async def app_exception_handler(request: Request, exc: AppException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "code": exc.code},
        )

    @app.get("/health", tags=["Health"])
    async def health_check():
        redis_health = await cache_service.health()
        mongo_status = "connected"
        try:
            await get_database().command("ping")
        except Exception:
            mongo_status = "error"
        return {
            "status": "ok" if mongo_status == "connected" else "degraded",
            "app": settings.APP_NAME,
            "mongodb": mongo_status,
            "redis": redis_health,
        }

    app.include_router(api_v1_router)
    return app


app = create_app()
