from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi.errors import RateLimitExceeded

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.rate_limit import limiter
from app.services.storage_service import upload_root


class _GZipExceptAuth(GZipMiddleware):
    """Compress JSON (store pages fetch ~200 KB of it; gzip makes that ~10x smaller) — except /auth responses, which carry
    tokens: compressing secrets next to attacker-influenced text is what the BREACH attack exploits."""

    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self._plain = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith(f"{settings.API_V1_PREFIX}/auth"):
            return await self._plain(scope, receive, send)
        return await super().__call__(scope, receive, send)


async def _rate_limited(request: Request, exc: RateLimitExceeded):
    """Same JSON shape as every other error (slowapi's default is a different format)."""
    return JSONResponse(status_code=429, headers={"Retry-After": "60"},
                        content={"detail": "Too many requests. Please wait a minute and try again.", "code": "rate_limited"})


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        description="E-commerce management API — authentication, catalogue, pricing, orders, GST and reports.",
        docs_url="/docs" if settings.DOCS_ENABLED else None,
        redoc_url="/redoc" if settings.DOCS_ENABLED else None,
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json" if settings.DOCS_ENABLED else None,
    )

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limited)
    register_exception_handlers(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,  # needed for the httpOnly refresh cookie
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
        expose_headers=["Content-Disposition"],  # so downloads keep the server's file name
    )

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        path = request.url.path
        if path.startswith("/uploads/"):
            # file names are random and never reused, so browsers and CDNs may keep them for a year
            response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'")
        elif path.startswith(settings.API_V1_PREFIX):
            # API answers are personal (prices depend on membership, orders, invoices): never stored by proxies
            response.headers.setdefault("Cache-Control", "no-store")
        if settings.is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    app.add_middleware(_GZipExceptAuth, minimum_size=1024)
    app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    # Validated uploads (logo, product images). In production serve this folder from the CDN / web server.
    app.mount("/uploads", StaticFiles(directory=upload_root()), name="uploads")
    return app


app = create_app()
