import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.api.account_page import router as account_page_router
from app.api.privacy_page import router as privacy_page_router
from app.api.app_links import router as app_links_router
from app.api.v1.router import api_router
from app.core.config import settings
from app.services import scheduler
from app.services.plan import PlanLimitReached


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(scheduler.run_forever()) if settings.scheduler_enabled else None
    yield
    if task:
        task.cancel()


# The API reference lists every endpoint, so it is only served while developing.
_show_docs = settings.app_env != "production" and not settings.on_render

app = FastAPI(
    lifespan=lifespan,
    title=settings.app_name,
    openapi_url=f"{settings.api_prefix}/openapi.json" if _show_docs else None,
    docs_url=f"{settings.api_prefix}/docs" if _show_docs else None,
    redoc_url=f"{settings.api_prefix}/redoc" if _show_docs else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Accept",
        "X-Auth-Retry",
        "X-Requested-With",
    ],
)

app.add_middleware(GZipMiddleware, minimum_size=1024)

app.include_router(api_router, prefix=settings.api_prefix)
app.include_router(account_page_router)
app.include_router(privacy_page_router)
app.include_router(app_links_router)


@app.exception_handler(PlanLimitReached)
async def plan_limit_reached(_: Request, exc: PlanLimitReached) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name}
