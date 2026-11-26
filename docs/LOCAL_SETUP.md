# Run New Supermarket on your own computer

This guide takes you from the zip file to a working shop at **http://localhost:3000**, with the admin panel, a demo catalogue and test payments. It works on Windows, macOS and Linux. Plan on 20–30 minutes the first time.

You will run three things:

| Part | What it is | Address |
|---|---|---|
| MySQL | The database | `localhost:3306` |
| Backend | FastAPI (Python) | http://localhost:8000 (API docs at http://localhost:8000/docs) |
| Frontend | Next.js shop + admin | http://localhost:3000 |

Keep two terminal windows open: one for the backend, one for the frontend.

---

## 1. Install the tools (one time)

| Tool | Version | Check with | Get it |
|---|---|---|---|
| Python | 3.11, 3.12 or 3.13 (tested on 3.13) | `python --version` (macOS/Linux: `python3 --version`) | https://www.python.org/downloads/. On Windows, tick **"Add python.exe to PATH"** |
| Node.js | 20.9 or newer (tested on 22 LTS) | `node --version` | https://nodejs.org (LTS) |
| MySQL | 8.0 or 8.4 | `mysql --version` | https://dev.mysql.com/downloads/mysql/ (Windows: "MySQL Installer"; macOS: `brew install mysql`; Ubuntu: `sudo apt install mysql-server`) |

**MySQL 8 is required.** MariaDB and MySQL 5.7 won't work, because the GST report uses `JSON_TABLE`.

Make sure MySQL is running:

- **Windows:** the "MySQL80" service in Services.
- **macOS:** `brew services start mysql`.
- **Linux:** `sudo systemctl start mysql`.

---

## 2. Unzip the project

Unzip `ecommerce-phase12.zip`. You get a folder `ecommerce/` containing `backend/`, `frontend/`, `deploy/` and `docs/`. Every command below is run from inside that folder, unless it says otherwise.

---

## 3. Create the database (one time)

Open the MySQL prompt:

- **Windows:** "MySQL 8.0 Command Line Client" from the Start menu.
- **macOS/Linux:** `mysql -u root -p`, or `sudo mysql` on Ubuntu.

Then paste:

```sql
CREATE DATABASE ecom      CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE ecom_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'ecom'@'localhost' IDENTIFIED BY 'ecom_pass';
CREATE USER 'ecom'@'127.0.0.1' IDENTIFIED BY 'ecom_pass';
GRANT ALL ON ecom.*      TO 'ecom'@'localhost';
GRANT ALL ON ecom_test.* TO 'ecom'@'localhost';
GRANT ALL ON ecom.*      TO 'ecom'@'127.0.0.1';
GRANT ALL ON ecom_test.* TO 'ecom'@'127.0.0.1';
FLUSH PRIVILEGES;
EXIT;
```

- `ecom` holds the shop's data.
- `ecom_test` is only used by the automated tests.
- `ecom_pass` is fine on your own computer. Never use it on a server.

---

## 4. Start the backend (terminal 1)

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment. Do this every time you open a new terminal for the backend:

| System | Command |
|---|---|
| Windows (PowerShell) | `.venv\Scripts\Activate.ps1` |
| Windows (cmd) | `.venv\Scripts\activate.bat` |
| macOS / Linux | `source .venv/bin/activate` |

Your prompt now starts with `(.venv)`. Next, install the packages and create the settings file:

```bash
pip install -r requirements-dev.txt
```

Copy the example settings to `.env`:

- **Windows:** `copy .env.example .env`
- **macOS/Linux:** `cp .env.example .env`

Open `backend/.env` in any text editor and change two things:

- **`JWT_SECRET_KEY`:** paste a long random value. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(64))"`.
- **`SUPERADMIN_EMAIL` / `SUPERADMIN_PASSWORD`:** the owner account that will be created. You can keep `superadmin@example.com` / `ChangeMe@123` for local use.

Everything else can stay as it is for local use:

- payments use the built-in test gateway (`PAYMENT_GATEWAY=fake`);
- emails and SMS are printed to the terminal (`console`).

Create the tables and the basic data:

```bash
alembic upgrade head              # creates all tables (11 migrations)
python -m app.seeds.seed          # roles, permissions, settings, website pages, the super admin
```

Optional demo data, recommended the first time:

```bash
python -m app.seeds.seed --demo-plans   # Silver 5 %, Gold 10 %, Platinum 15 % membership plans
python -m app.seeds.demo_catalog        # 19 products with images, banners, reviews and 3 demo customers
```

Start the API:

```bash
uvicorn app.main:app --reload --port 8000
```

Check it at http://localhost:8000/api/v1/health. You should see `{"status":"ok","database":"ok"}`. The interactive API documentation is at http://localhost:8000/docs.

---

## 5. Start the frontend (terminal 2)

```bash
cd frontend
npm install
```

Copy the frontend settings:

- **Windows:** `copy .env.local.example .env.local`
- **macOS/Linux:** `cp .env.local.example .env.local`

It contains one line, `NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1`. Leave it as is. Then start the site:

```bash
npm run dev
```

Open **http://localhost:3000**.

For a faster, production-like run, use `npm run build` then `npm run start` instead of `npm run dev`.

---

## 6. Sign in and look around

| Who | Email | Password | Lands on |
|---|---|---|---|
| Owner (super admin) | `superadmin@example.com` (or what you put in `.env`) | `ChangeMe@123` (or yours) | `/admin`, the full admin panel |
| Demo customers (after `demo_catalog`) | `demo.shopper1@example.com`, `demo.shopper2@example.com`, `demo.shopper3@example.com` | `Demo@12345` | `/account` |
| New customer | Register at http://localhost:3000/register | your choice | `/account` |

**A suggested first tour:**

1. **Admin → Administration → Settings → Company information.** Enter your company name, GSTIN and state; the state decides CGST + SGST vs IGST.
2. **Admin → Catalogue → Products.** Open a product to see purchase cost, sale value, MRP, GST and the member prices for each plan.
3. **The shop.** Open http://localhost:3000 in a private window, register a customer, add products to the cart and check out.
   - "Pay online" opens a clearly labelled **test payment** window, where you choose success or failure. No money moves.
   - "Cash on delivery" places the order directly.
4. **Admin → Sales → Orders.** Move the order through processing → packed → shipped (add a delivery partner first, under Sales → Shipping → Delivery partners) → delivered. The GST invoice is issued at dispatch.
5. **Admin → Sales → Reports.** Sales, GST, products, P&L and more, with PDF / Excel / CSV export.

---

## 7. Background jobs (optional locally)

The background worker sends queued emails and SMS, and cancels unpaid online orders when the payment window ends. Locally, messages are only printed to the terminal, so you only need the worker to try those features. Run it in a third terminal from `backend/`, with `.venv` active:

```bash
python -m app.jobs.worker
```

In-app notifications (the bell) appear without it.

---

## 8. Everyday use

| Task | Command |
|---|---|
| Start again tomorrow | Terminal 1: `cd backend`, activate `.venv`, `uvicorn app.main:app --reload --port 8000`. Terminal 2: `cd frontend`, `npm run dev` |
| Stop | `Ctrl + C` in each terminal |
| After updating the code | `pip install -r requirements-dev.txt`, `alembic upgrade head`, `python -m app.seeds.seed` (all safe to repeat); `npm install` in `frontend/` |
| Start over with an empty shop | In MySQL: `DROP DATABASE ecom; CREATE DATABASE ecom CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;`, then repeat the `alembic` and `seed` steps |
| Turn on real payments / email / SMS | See README §5 and §7 (Razorpay keys, SMTP, MSG91 or Twilio in `backend/.env`) |

---

## 9. Run the automated tests (optional)

**Backend** (674 tests, about 3 minutes; uses `ecom_test`, rebuilt on every run):

```bash
cd backend
pytest -q
```

**Browser tests** (47 tests, about 12 minutes; builds the site, then starts both servers itself). Stop your own `uvicorn` and `npm run dev` first, so ports 3000 and 8000 are free:

```bash
cd frontend
npx playwright install chromium
npm run test:e2e
```

---

## 10. Troubleshooting

| Problem | Fix |
|---|---|
| `python` not found (Windows) | Reinstall Python with "Add python.exe to PATH" ticked, or use `py` in place of `python` |
| PowerShell refuses `Activate.ps1` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or use `cmd` and `activate.bat` |
| `Access denied for user 'ecom'` | The user or grants from step 3 are missing. Run them again, including the `127.0.0.1` lines |
| `Can't connect to MySQL server` | MySQL isn't running (step 1), or it uses a port other than 3306: change the port in `DATABASE_URL` |
| `Unknown collation` or `JSON_TABLE` errors | You're on MariaDB or MySQL 5.7. Install MySQL 8 |
| The site loads but shows "Cannot reach the server" | The backend isn't running, or `frontend/.env.local` points elsewhere. Check http://localhost:8000/api/v1/health |
| CORS error in the browser console | Open the site as `http://localhost:3000` (or `127.0.0.1:3000`), the addresses allowed in `CORS_ORIGINS`. Add others there if needed |
| Sign-in says "Too many requests" or "Too many wrong passwords for this account" | The per-minute sign-in limit, or the account lockout after 10 wrong passwords. Wait a minute (or 15 minutes for the lockout), or set `RATE_LIMIT_ENABLED=false` in `backend/.env` for local testing |
| Port 3000 or 8000 already in use | Close the other program, or start on another port: `npm run dev -- -p 3001` (then add `http://localhost:3001` to `CORS_ORIGINS`), or `uvicorn … --port 8001` (then update `NEXT_PUBLIC_API_URL`) |
| Changed `.env.local` but nothing happened | Restart `npm run dev`. With `npm run start`, run `npm run build` again: the API address is built into the site |

**Going live** on a real server is a different procedure (Docker, HTTPS, backups): see `docs/DEPLOYMENT.md`.
