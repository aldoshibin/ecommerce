# Deployment

One server running Docker. The stack lives in `deploy/` and has five services. Only nginx is published.

| Service | Image | What it does |
|---|---|---|
| `nginx` | nginx:1.27-alpine | TLS, HTTP→HTTPS redirect, HSTS, gzip, per-IP rate limit, 6 MB body cap, routes `/api` `/uploads` `/docs` to the API and everything else to the web app |
| `web` | `frontend/Dockerfile` | Next.js (`next start`), runs as the non-root `node` user |
| `api` | `backend/Dockerfile` | FastAPI on uvicorn (2 processes). On start it waits for MySQL, then runs `alembic upgrade head` and the idempotent seed. Runs as uid 10001 |
| `worker` | same image as `api` | `python -m app.jobs.worker`: sends queued email/SMS every 30 s and cancels unpaid online orders every 5 min. Stops cleanly on SIGTERM |
| `db` | mysql:8.4 | utf8mb4. Its data is kept in the `db_data` volume |

Uploaded images are kept in the `uploads` volume.

## 1. First install

```bash
git clone <repo> /srv/ecommerce && cd /srv/ecommerce/deploy
cp .env.production.example .env && chmod 600 .env
```

Fill in **every** value in `.env`:

- **Secrets:** generate with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`. Use URL-safe values for `DB_PASSWORD`, because it goes into a connection URL.
- **`SERVER_NAME`:** your host name, for example `shop.example.com`. Use it again in `PUBLIC_SITE_URL` and `CORS_ORIGINS`.
- **`SUPERADMIN_EMAIL` and `SUPERADMIN_PASSWORD`:** the first owner account. These are used only on the first start; the sample password is refused. Change the password in the app afterwards.
- **Razorpay:** live keys, plus a webhook pointing at `https://<SERVER_NAME>/api/v1/payments/webhook/razorpay` for the `payment.captured`, `order.paid`, `payment.failed`, `refund.processed` and `refund.failed` events. The webhook secret goes into `RAZORPAY_WEBHOOK_SECRET`.
- **SMTP** (and SMS, if you use it).

**TLS certificate:** put `fullchain.pem` and `privkey.pem` in `deploy/certs/`. With Let's Encrypt:

```bash
# one-off, before nginx is running (port 80 must be free)
docker run --rm -p 80:80 -v /etc/letsencrypt:/etc/letsencrypt certbot/certbot certonly --standalone -d shop.example.com
ln -sf /etc/letsencrypt/live/shop.example.com/fullchain.pem certs/fullchain.pem
ln -sf /etc/letsencrypt/live/shop.example.com/privkey.pem  certs/privkey.pem
# renewal (cron, monthly): certbot renew --webroot -w /var/www/certbot && docker compose exec nginx nginx -s reload
```

**Start it:**

```bash
docker compose up -d --build
docker compose ps                         # api / web show "healthy"; worker and nginx are running
docker compose logs api | head -30        # migrations ran, "Seed complete", uvicorn started
```

**Smoke-test it from any machine that has the frontend checked out:**

```bash
cd frontend && npm ci && npx playwright install chromium
SMOKE_URL=https://shop.example.com SMOKE_ADMIN_EMAIL=… SMOKE_ADMIN_PASSWORD=… node scripts/prod-smoke.mjs
```

This runs 20 read-only checks and is safe on the live shop. On a **staging** copy, add `--write`. That adds 12 more checks (32 in all), covering the purchase path end to end: catalogue, image upload, registration, cart, COD order, admin view, the email sent by the worker, and an online-payment attempt.

### The API refuses to start with unsafe settings

When `ENVIRONMENT=production`, start-up stops and lists every problem it finds:

- a JWT secret shorter than 32 characters, or the sample one;
- `PAYMENT_GATEWAY` other than `razorpay`, or missing Razorpay keys;
- `COOKIE_SECURE=false`;
- `CORS_ORIGINS` containing `*`, `http://` or localhost;
- `PUBLIC_SITE_URL` not on https;
- the sample database password;
- on a fresh database, the sample super-admin password.

## 2. Updating

```bash
cd /srv/ecommerce && git pull
deploy/scripts/backup.sh                  # always back up before an update
cd deploy && docker compose up -d --build # the api runs new migrations before it serves traffic; worker and web wait for it
```

Migrations are forward-only in production. To roll back code, restore the backup taken before the update (see §4).

## 3. Operations

| Task | Command |
|---|---|
| Logs | `docker compose logs -f api worker` |
| Shell / one-off job | `docker compose exec api python -m app.jobs.expire_orders` |
| Turn Swagger on temporarily | set `DOCS_ENABLED=true` in `.env`, then `docker compose up -d api` (served at `/docs`) |
| Restart one service | `docker compose restart web` |
| Health | `curl https://shop.example.com/api/v1/health` returns `{"status":"ok","database":"ok"}` |

**Rate limits:**

- nginx allows 20 requests/s per IP (burst 40), and is stricter on `/api/v1/auth`.
- The API allows `AUTH_RATE_LIMIT` per IP for sign-in and similar routes, counted per uvicorn process.
- After `LOGIN_MAX_FAILURES` wrong passwords, the account is locked for `LOGIN_LOCK_MINUTES`. This lock is kept in the database, so it is exact.
- nginx overwrites `X-Forwarded-For`, so clients cannot fake their IP to dodge the limits. This was tested: 30 attempts with forged headers were cut off after 10.

## 4. Backups

```bash
deploy/scripts/backup.sh                  # → deploy/backups/<timestamp>/{db.sql.gz, uploads.tar.gz, SHA256SUMS}
```

- It dumps with `--single-transaction`, so the shop stays online during the backup.
- A dump without its completion line counts as a failure.
- Files are owner-only.
- Backups older than `KEEP_DAYS` (14) are pruned.

Schedule it, and copy the folder off the server (for example with rclone or restic to object storage):

```
30 2 * * *  /srv/ecommerce/deploy/scripts/backup.sh >> /var/log/ecommerce-backup.log 2>&1
```

**Restore:**

```bash
cd /srv/ecommerce/deploy && docker compose stop web worker
scripts/restore.sh backups/20261120-023000      # checks SHA256SUMS, asks you to type "yes"
docker compose start web worker
```

The restore was rehearsed end to end. The database was dropped and the uploads wiped, then a restore from backup brought back identical order, product, user and invoice counts, identical order totals, and every image. A backup with a changed byte was refused.

**Without Docker,** both scripts take `MODE=host DB_HOST=… UPLOADS_DIR=…`.

## 5. Updating dependencies

- **Backend:** `requirements.txt` holds ranges. The images install `requirements.lock`, which holds the exact versions the test suite passed with. To update:

  ```bash
  cd backend
  pip install -U -r requirements-dev.txt          # in your dev venv
  timeout 590 python -m pytest -q                 # must be green
  python -m venv /tmp/lock && /tmp/lock/bin/pip install -r requirements.txt -c <(pip freeze)
  (echo "# Exact versions verified by the test suite. Regenerate: see docs/DEPLOYMENT.md"; /tmp/lock/bin/pip freeze) > requirements.lock
  pip-audit -r requirements.lock --no-deps --disable-pip   # must say "No known vulnerabilities found"
  ```

- **Frontend:** run `npm update`, then `npm audit` (must report 0) and `npm run test:e2e`.

## 6. Without Docker

The same layout works on a plain VM:

1. Create a venv from `requirements.lock`.
2. Run the API with `backend/docker/entrypoint.sh` (set `RUN_MIGRATIONS=1`) and the uvicorn command from `backend/Dockerfile`, bound to 127.0.0.1.
3. Run `python -m app.jobs.worker` as a second systemd service.
4. Build the web app with `NEXT_PUBLIC_API_URL=https://<host>/api/v1 npm run build`, then run `next start` bound to 127.0.0.1.
5. Use `deploy/nginx/templates/default.conf.template` with the three variables substituted:
   - `API_UPSTREAM=127.0.0.1:8000`
   - `WEB_UPSTREAM=127.0.0.1:3000`
   - `SERVER_NAME`

   On nginx older than 1.25.1, write `listen 443 ssl http2;` in place of `listen 443 ssl;` plus `http2 on;`.

This is exactly the layout the Phase 12 production rehearsal ran, with `ENVIRONMENT=production` and TLS.
