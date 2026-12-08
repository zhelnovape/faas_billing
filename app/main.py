from fastapi import FastAPI

from app.api.routes import audit, billing, clients, functions, health, metrics, tariffs
from app.core.config import get_settings
from app.middleware.body_limit import BodyLimitMiddleware
from app.middleware.request_id import request_id_middleware

settings = get_settings()

app = FastAPI(title=settings.app_name, debug=settings.debug)

app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_body_bytes)
app.middleware("http")(request_id_middleware)

app.include_router(health.router)
app.include_router(clients.router, prefix="/api/v1")
app.include_router(tariffs.router, prefix="/api/v1")
app.include_router(functions.router, prefix="/api/v1")
app.include_router(metrics.router, prefix="/api/v1")
app.include_router(billing.router, prefix="/api/v1")
app.include_router(audit.router, prefix="/api/v1")
