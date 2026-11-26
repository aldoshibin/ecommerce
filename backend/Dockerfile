# API + worker image. Build from the backend folder:   docker build -t ecommerce-api backend
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Exact, audited versions (see docs/DEPLOYMENT.md "Updating dependencies"). All are prebuilt wheels: no compiler needed.
COPY requirements.lock .
RUN pip install -r requirements.lock

# Non-root user; uploads live on a volume owned by it.
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home /app --shell /usr/sbin/nologin app \
 && mkdir -p /app/uploads && chown app:app /app/uploads

COPY --chown=app:app alembic.ini ./
COPY --chown=app:app alembic ./alembic
COPY --chown=app:app app ./app
COPY --chown=app:app certs ./certs
COPY --chown=app:app docker/entrypoint.sh /usr/local/bin/entrypoint.sh

USER app
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"

# ENTRYPOINT ["entrypoint.sh"]
ENTRYPOINT ["sh", "/usr/local/bin/entrypoint.sh"]
# --proxy-headers + FORWARDED_ALLOW_IPS: trust X-Forwarded-For from nginx only, so rate limits see real client IPs.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS:-127.0.0.1}\" --workers \"${API_WORKERS:-2}\" --no-server-header"]
