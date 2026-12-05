"""FastAPI application: CORS, health/readiness, structured logging, errors."""
import json
import logging
import sys
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import engine, init_db
from app.routers import (admin, agents, auth, autonomy, brain, decisions, documents,
                       integrations, jobs, memory, models, profile, tasks,
                       training, webhooks, workspaces)

logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
logger = logging.getLogger("company-brain")

app = FastAPI(title="Company Brain API", version="0.10.0",
              description="Autonomous Enterprise Company Brain — Phase 7 professional polish (enterprise UX) + no-login demo access")

app.add_middleware(
    CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = str(uuid.uuid4())[:8]
    start = time.time()
    try:
        response = await call_next(request)
    except Exception:
        logger.error(json.dumps({"event": "request_error", "request_id": request_id,
                                 "path": request.url.path}))
        raise
    logger.info(json.dumps({"event": "request", "request_id": request_id,
                            "method": request.method, "path": request.url.path,
                            "status": response.status_code,
                            "ms": round((time.time() - start) * 1000, 1)}))
    response.headers["X-Request-Id"] = request_id
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logger.error(json.dumps({"event": "unhandled_error", "path": request.url.path,
                             "error": str(exc)}))
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.on_event("startup")
def startup():
    init_db()


@app.get("/health")
def health():
    return {"status": "ok", "service": "company-brain", "version": "0.10.0"}


@app.get("/readiness")
def readiness():
    try:
        with engine.connect() as conn:
            conn.execute(__import__("sqlalchemy").text("SELECT 1"))
        return {"status": "ready", "database": "ok"}
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(status_code=503,
                            content={"status": "not_ready", "database": str(exc)})


app.include_router(auth.router, prefix="/api/v1")
app.include_router(workspaces.router, prefix="/api/v1")
app.include_router(documents.router, prefix="/api/v1")
app.include_router(brain.router, prefix="/api/v1")
app.include_router(tasks.router, prefix="/api/v1")
app.include_router(agents.router, prefix="/api/v1")
app.include_router(integrations.router, prefix="/api/v1")
app.include_router(models.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(training.router, prefix="/api/v1")
app.include_router(decisions.router, prefix="/api/v1")
app.include_router(memory.router, prefix="/api/v1")
app.include_router(profile.router, prefix="/api/v1")
app.include_router(jobs.router, prefix="/api/v1")
app.include_router(webhooks.router, prefix="/api/v1")
app.include_router(autonomy.router, prefix="/api/v1")
