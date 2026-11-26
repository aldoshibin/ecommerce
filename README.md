# New Supermarket — E-Commerce Management System

Next.js (JSX) storefront + admin, FastAPI backend, MySQL 8. Built phase by phase; **all 12 phases are complete and tested**, including the security review, performance work and a production deployment rehearsal.

- Architecture, full DB schema, pricing engine spec → [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- Progress checklist → [`docs/PROGRESS.md`](docs/PROGRESS.md)
- Test report → [`docs/TEST_REPORT.md`](docs/TEST_REPORT.md)
- Running it on your own computer, step by step (Windows / macOS / Linux) → [`docs/LOCAL_SETUP.md`](docs/LOCAL_SETUP.md)
- Deploying to a server (Docker Compose, nginx, TLS, backups) → [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)

## Prerequisites
Python 3.11+, Node 20+, MySQL 8.0+.

## 1. Database
```sql
CREATE DATABASE ecom      CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE ecom_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'ecom'@'localhost' IDENTIFIED BY 'ecom_pass';
GRANT ALL ON ecom.*      TO 'ecom'@'localhost';
GRANT ALL ON ecom_test.* TO 'ecom'@'localhost';
```

## 2. Backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt                      # app + test tools (production images install requirements.lock)
cp .env.example .env                                     # set JWT_SECRET_KEY and SUPERADMIN_* values
alembic upgrade head                                     # create tables
python -m app.seeds.seed                                 # roles, permissions, settings, super admin
# optional: python -m app.seeds.seed --demo-plans        # sample Silver / Gold / Platinum membership plans
# optional: python -m app.seeds.demo_catalog              # demo shop: 19 products with images, reviews, banners
uvicorn app.main:app --reload --port 8000
```
API docs: http://localhost:8000/docs (turned off in production unless `DOCS_ENABLED=true`)

## 3. Frontend
```bash
cd frontend
npm install
cp .env.local.example .env.local                         # NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
npm run dev                                              # http://localhost:3000
```
Sign in with the `SUPERADMIN_EMAIL` / `SUPERADMIN_PASSWORD` from `backend/.env`, or register a customer at `/register`.

> The UI components in `components/ui` follow shadcn's source; `components.json` is included, so `npx shadcn add <component>` works for adding more.

## 4. Tests
```bash
cd backend && pytest -v                                  # 674 tests, uses ecom_test (rebuilt from migrations each run)
cd frontend && npx playwright install chromium && npm run test:e2e   # 47 E2E tests; builds, then starts both servers
```

Coverage: `pytest --cov=app` for code lines; `ROUTE_COVERAGE=routes.json pytest` writes the list of API routes the suite called.

Security and performance checks:

```bash
pip-audit -r requirements.lock --no-deps --disable-pip   # dependency advisories (pinned versions)
bandit -q -r app -ll                                     # static analysis
cd ../frontend && npm audit
# a year of data (21,900 orders) in a separate database, then timings and query counts:
cd ../backend && export PERF_DATABASE_URL='mysql+pymysql://ecom:ecom_pass@127.0.0.1:3306/ecom_perf?charset=utf8mb4'
python scripts/perf_seed.py && python scripts/bench.py
```

## 5. Payments (Razorpay)
Out of the box `PAYMENT_GATEWAY=fake`: a clearly labelled test payment window, no money moves. For real payments set in `backend/.env`:
```
PAYMENT_GATEWAY=razorpay
RAZORPAY_KEY_ID=rzp_test_…        # test keys first, live keys at go-live
RAZORPAY_KEY_SECRET=…
RAZORPAY_WEBHOOK_SECRET=…          # the secret you enter for the webhook in Razorpay
```
In the Razorpay Dashboard add a webhook to `https://<your-api-domain>/api/v1/payments/webhook/razorpay` for `payment.captured`, `payment.failed`, `order.paid`, `refund.processed`, `refund.failed`.
Unpaid online orders are cancelled after the payment window by the background worker (`python -m app.jobs.worker`, see below), which frees their stock.

## 6. Shipping, invoices and returns
- Set up **Shipping → Delivery methods** (Standard delivery is created from your old shipping charge) and **Delivery partners** (with tracking links like `https://…?awb={tracking}`) before shipping orders.
- Fill in **Settings → Company information** (legal name, GSTIN, PAN, address): it is printed on every invoice and frozen into it when issued.
- Invoice PDFs use the DejaVu fonts bundled in `backend/app/assets/fonts` (for the ₹ sign); `reportlab` is in `requirements.txt`.

## 7. Notifications and reports
- Messages: **Notifications & offers → Messages** — edit the in-app / email / SMS text for each event, switch channels on or off, and send yourself a test.
- Email: `EMAIL_BACKEND=smtp` + `SMTP_*` (works with SES, Zoho, Gmail Workspace SMTP…). SMS: `SMS_BACKEND=msg91` + `MSG91_AUTH_KEY` (paste each DLT template id into the SMS template), or `twilio` + `TWILIO_*`. Then turn SMS on in **Settings → Notifications**. Set `PUBLIC_SITE_URL` to your shop's address.
- Run the background worker: `python -m app.jobs.worker`. It sends queued email/SMS every 30 s, along with membership expiry reminders, and cancels unpaid orders every 5 min. In-app messages appear without it. The Docker stack runs it as the `worker` service.
- Reports: **Sales → Reports** (PDF / Excel / CSV export). Grant `reports.profit` only to people who may see purchase values, costs and profit.

## 8. Production
Deploy with Docker Compose. The procedure is in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md):

```bash
cd deploy && cp .env.production.example .env      # fill in every value
# put fullchain.pem + privkey.pem in deploy/certs/
docker compose up -d --build                      # nginx (TLS) · web · api (migrates on start) · worker · MySQL
```

- With `ENVIRONMENT=production` the API refuses to start with unsafe settings and lists what to fix: a weak JWT secret, the test gateway, non-secure cookies, http origins or the sample passwords.
- After deploying, check the site with `node frontend/scripts/prod-smoke.mjs` (read-only; add `--write` on staging).
- Back up nightly with `deploy/scripts/backup.sh`. Restore with `deploy/scripts/restore.sh <folder>`.
- If the API and site are on different sites (not just subdomains), set `COOKIE_SAMESITE=none` (requires HTTPS). The provided nginx serves both from one domain.
