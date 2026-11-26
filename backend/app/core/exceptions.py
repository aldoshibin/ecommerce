import logging
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class AppError(Exception):
    """Domain error with an HTTP status and a stable machine-readable code."""

    def __init__(self, message: str, code: str = "error", status_code: int = status.HTTP_400_BAD_REQUEST):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class NotFound(AppError):
    def __init__(self, message: str = "Not found"):
        super().__init__(message, "not_found", status.HTTP_404_NOT_FOUND)


class Conflict(AppError):
    def __init__(self, message: str, code: str = "conflict"):
        super().__init__(message, code, status.HTTP_409_CONFLICT)


class Unauthorized(AppError):
    def __init__(self, message: str = "Not authenticated", code: str = "unauthorized"):
        super().__init__(message, code, status.HTTP_401_UNAUTHORIZED)


class Forbidden(AppError):
    def __init__(self, message: str = "You do not have permission to perform this action"):
        super().__init__(message, "forbidden", status.HTTP_403_FORBIDDEN)


class FieldErrors(AppError):
    """Validation errors tied to specific fields, e.g. {"variants.0.sku": "SKU already in use"}."""

    def __init__(self, errors: dict[str, str], message: str = "Some fields are invalid",
                 code: str = "validation_error", status_code: int = 422):
        super().__init__(message, code, status_code)
        self.errors = errors


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        content = {"detail": exc.message, "code": exc.code}
        field_errors = getattr(exc, "errors", None)
        if field_errors:
            content["errors"] = [{"field": k, "message": v} for k, v in field_errors.items()]
        return JSONResponse(status_code=exc.status_code, content=content, headers=headers)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception):
        # Log the details for us; never send them to the browser.
        logging.getLogger("app.errors").exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Something went wrong on our side. Please try again.",
                                                      "code": "internal_error"})

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        errors = []
        for e in exc.errors():
            loc = [str(p) for p in e.get("loc", []) if p not in ("body", "query", "path")]
            errors.append({"field": ".".join(loc) or None, "message": e.get("msg", "Invalid value")})
        return JSONResponse(
            status_code=422,
            content={"detail": "Validation failed", "code": "validation_error", "errors": errors},
        )
