"""LabLend application entry point."""

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware

from . import api, web
from .config import settings
from .db import engine, init_db
from .seed import seed_demo_data
from .services import ServiceError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("lablend")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if settings.seed_demo_data:
        seed_demo_data()
    log.info("LabLend started (storage backend: %s)", settings.storage_backend)
    yield


app = FastAPI(
    title="LabLend API",
    version="1.0.0",
    description="Lab equipment booking. Authenticate with a session or 'Authorization: Bearer <token>'.",
    lifespan=lifespan,
)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,          # signs the session cookie so it cannot be forged
    session_cookie="lablend_session",
    max_age=8 * 3600,
    same_site="lax",                         # browser won't send it on cross-site form posts (CSRF protection)
    https_only=settings.public_base_url.startswith("https://"),
)


@app.middleware("http")
async def access_log(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    if request.url.path != "/health":       # health checks run every few seconds; keep logs readable
        log.info("%s %s -> %s (%.0f ms)", request.method, request.url.path, response.status_code,
                 (time.perf_counter() - started) * 1000)
    return response


@app.exception_handler(ServiceError)
async def service_error_handler(request: Request, exc: ServiceError):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": exc.message}, status_code=exc.status_code)
    return web.templates.TemplateResponse(
        request, "error.html", {"user": None, "messages": [], "status": exc.status_code, "message": exc.message},
        status_code=exc.status_code,
    )


@app.exception_handler(web.LoginRequired)
async def login_required_handler(request: Request, _exc: web.LoginRequired):
    return RedirectResponse(f"/login?next={quote(request.url.path)}", status_code=303)


@app.get("/health", include_in_schema=False)
def health():
    """Used by the Docker health check: the app is healthy only if the database answers."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        log.exception("Health check failed: database unreachable")
        return JSONResponse({"status": "error", "database": "unreachable"}, status_code=503)
    return {"status": "ok", "database": "ok", "storage": settings.storage_backend}


app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
app.include_router(api.router)
app.include_router(web.router)
