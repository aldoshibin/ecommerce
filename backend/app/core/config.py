import json
from typing import Annotated
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration comes from environment variables / .env.

    Business configuration (GST, membership, shipping...) is NOT here: it lives in
    the `system_settings` table so admins can change it at runtime.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "E-Commerce Management System"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "mysql+pymysql://ecom:ecom_pass@127.0.0.1:3306/ecom?charset=utf8mb4"
    TEST_DATABASE_URL: str = "mysql+pymysql://ecom:ecom_pass@127.0.0.1:3306/ecom_test?charset=utf8mb4"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20

    JWT_SECRET_KEY: str = "change-me"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    REFRESH_COOKIE_NAME: str = "refresh_token"
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    COOKIE_DOMAIN: str | None = None

    # comma-separated in the environment (CORS_ORIGINS=https://a.in,https://www.a.in); NoDecode stops pydantic-settings
    # from trying to read it as JSON first (which made the documented format crash on start-up)
    CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    RATE_LIMIT_ENABLED: bool = True
    AUTH_RATE_LIMIT: str = "10/minute"
    LOGIN_MAX_FAILURES: int = 10            # wrong passwords for one account within LOGIN_LOCK_MINUTES → locked for that long
    LOGIN_LOCK_MINUTES: int = 15
    DOCS_ENABLED: bool = True               # Swagger at /docs (spec requirement); restrict by IP at the proxy if you prefer

    BCRYPT_ROUNDS: int = 12

    # Uploaded files are stored under UPLOAD_DIR and served at /uploads.
    UPLOAD_DIR: str = "uploads"
    MAX_IMAGE_UPLOAD_MB: int = 2
    MAX_PRODUCT_IMAGE_MB: int = 5

    # Payments. "razorpay" talks to Razorpay with the keys below; "fake" is a local stand-in for
    # development and automated tests (it signs payments like Razorpay does, with FAKE_GATEWAY_SECRET).
    PAYMENT_GATEWAY: str = "fake"
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""
    RAZORPAY_API_BASE: str = "https://api.razorpay.com/v1"
    FAKE_GATEWAY_SECRET: str = "fake_key_secret_for_dev_only"
    FAKE_WEBHOOK_SECRET: str = "fake_webhook_secret_for_dev_only"

    # ---- notifications ----
    PUBLIC_SITE_URL: str = "http://localhost:3000"          # links in emails / SMS
    EMAIL_BACKEND: str = "console"                           # console | smtp (memory in tests)
    EMAIL_FROM: str = "no-reply@example.com"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_STARTTLS: bool = True
    SMTP_SSL: bool = False
    SMS_BACKEND: str = "console"                             # console | twilio | msg91 (memory in tests)
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_FROM: str = ""
    TWILIO_API_BASE: str = "https://api.twilio.com/2010-04-01"
    MSG91_AUTH_KEY: str = ""
    MSG91_API_BASE: str = "https://control.msg91.com/api/v5"
    NOTIFY_MAX_ATTEMPTS: int = 5

    SUPERADMIN_EMAIL: str = "superadmin@example.com"
    SUPERADMIN_PASSWORD: str = "ChangeMe@123"
    SUPERADMIN_NAME: str = "Super Admin"

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def split_origins(cls, v):
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                return json.loads(v)                    # also accept a JSON list
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @field_validator("COOKIE_DOMAIN", mode="before")
    @classmethod
    def empty_domain(cls, v):
        return v or None

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"


def production_problems(s: "Settings") -> list[str]:
    """Settings that are fine for development but unsafe with real customers. The API refuses to start with any of these."""
    if not s.is_production:
        return []
    p = []
    if s.JWT_SECRET_KEY in ("change-me", "change-me-to-a-long-random-string") or len(s.JWT_SECRET_KEY) < 32:
        p.append("JWT_SECRET_KEY must be a strong secret (>=32 chars) in production")
    if s.PAYMENT_GATEWAY != "razorpay":
        # the test gateway lets the browser produce its own "payment": never acceptable with real orders
        p.append("PAYMENT_GATEWAY must be 'razorpay' in production")
    if not (s.RAZORPAY_KEY_ID and s.RAZORPAY_KEY_SECRET and s.RAZORPAY_WEBHOOK_SECRET):
        p.append("RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET and RAZORPAY_WEBHOOK_SECRET must be set in production")
    if not s.COOKIE_SECURE:
        p.append("COOKIE_SECURE must be true in production (the refresh cookie may only travel over HTTPS)")
    bad = [o for o in s.CORS_ORIGINS if o == "*" or not o.startswith("https://") or "localhost" in o or "127.0.0.1" in o]
    if not s.CORS_ORIGINS or bad:
        p.append(f"CORS_ORIGINS must list your https:// site address(es) only in production (got {s.CORS_ORIGINS})")
    if not s.PUBLIC_SITE_URL.startswith("https://"):
        p.append("PUBLIC_SITE_URL must be your https:// site address in production")
    if "ecom_pass" in s.DATABASE_URL or "change-me" in s.DATABASE_URL:
        p.append("DATABASE_URL still uses the example database password")
    return p


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    problems = production_problems(s)
    if problems:
        raise RuntimeError("Unsafe production settings:\n- " + "\n- ".join(problems))
    return s


settings = get_settings()
