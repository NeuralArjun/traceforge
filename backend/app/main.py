"""TraceForge API application."""

import asyncio
import logging
from contextlib import asynccontextmanager

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select

from app.ai.providers import AIError
from app.api import assurance, capture, core, intel, ops
from app.browser.manager import browser_manager
from app.core.config import BACKEND_DIR, get_settings
from app.database.db import session_scope
from app.models.models import BrowserSession, User, WorkflowRun
from app.security.netguard import BlockedTarget
from app.services import automation
from app.services.github import GitHubError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # request lines can contain query secrets
log = logging.getLogger("traceforge")


def migrate() -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "head")


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings().generated_dir.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(migrate)
    with session_scope() as db:  # state that cannot survive a restart
        for row in db.scalars(select(BrowserSession).where(BrowserSession.status == "active")):
            row.status = "interrupted"
        for run in db.scalars(select(WorkflowRun).where(WorkflowRun.status == "running")):
            run.status = "interrupted"
        for user_id in db.scalars(select(User.id)):
            core.purge_expired(db, user_id)
    task = asyncio.create_task(automation.scheduler())
    yield
    task.cancel()
    await browser_manager.shutdown()


app = FastAPI(title="TraceForge", version="1.0.0", lifespan=lifespan,
              description="Discover. Understand. Test. Generate. Secure.")
app.add_middleware(
    CORSMiddleware, allow_origins=[o for o in get_settings().cors_origins.split(",") if o], allow_credentials=True,
    allow_methods=["*"], allow_headers=["content-type", "authorization", "x-traceforge"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def _problem(status: int):
    async def handler(_: Request, exc: Exception):
        return JSONResponse({"detail": str(exc)}, status_code=status)

    return handler


app.add_exception_handler(BlockedTarget, _problem(400))
app.add_exception_handler(ValueError, _problem(400))
app.add_exception_handler(AIError, _problem(502))
app.add_exception_handler(GitHubError, _problem(400))


@app.exception_handler(Exception)
async def unexpected(request: Request, exc: Exception):
    log.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse({"detail": "Unexpected server error. See the server log."}, status_code=500)


for module in (core, capture, intel, assurance, ops):
    app.include_router(module.router)


@app.get("/api/health", tags=["health"])
def health():
    return {"status": "ok", "version": app.version}


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    """Serve the built frontend in production."""
    root = get_settings().static_dir.resolve()
    if path.startswith(("api/", "ws/")) or not root.is_dir():
        raise HTTPException(404, "Not found")
    target = (root / path).resolve()
    return FileResponse(target if target.is_relative_to(root) and target.is_file() else root / "index.html")
