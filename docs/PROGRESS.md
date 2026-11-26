# Development Progress Checklist

Legend: ✅ done & tested · 🟡 in progress · ⬜ not started

## Pre-development
- ✅ Requirements analysed (docs/ARCHITECTURE.md §1), legal/tax assumptions recorded
- ✅ Architecture, folder structure and layering defined
- ✅ Full database schema designed for all modules (ARCHITECTURE.md §4)
- ✅ Pricing engine algorithm specified (ARCHITECTURE.md §5)
- ✅ API map per phase (ARCHITECTURE.md §6)

## Phase 1 — Setup, database, authentication & roles ✅
- ✅ FastAPI app factory, settings from environment, CORS allow-list, security headers
- ✅ MySQL 8 connection (SQLAlchemy 2 + PyMySQL), request-scoped sessions with rollback
- ✅ Alembic configured; migration `0001` (users, roles, permissions, role_permissions, refresh_tokens, user_addresses, system_settings, audit_logs) — upgrade and downgrade verified
- ✅ Idempotent seed: 3 roles, 19 permissions, 22 default business settings, first Super Admin
- ✅ bcrypt password hashing; JWT access tokens (15 min) with token-version revocation
- ✅ Rotating refresh tokens in httpOnly cookie, stored hashed, reuse detection revokes the family
- ✅ Register / login / refresh / logout / logout-all / me / change-password endpoints
- ✅ RBAC dependencies: `require_permissions`, `require_staff`, `require_customer`
- ✅ Super Admin role & permission management API (`/admin/roles`, `/admin/permissions`)
- ✅ Customer addresses API with strict ownership (404 for other users' rows)
- ✅ Audit logging (register, login, failed login, password change, logout-all, permission changes, token reuse)
- ✅ Rate limiting on auth endpoints; consistent error format (`detail`, `code`, `errors[]`)
- ✅ Next.js 16 (App Router, JSX only), Tailwind v4, shadcn components, Sonner, Lucide, RHF, Axios
- ✅ Axios client with in-memory access token and single-flight silent refresh
- ✅ AuthContext, route guards, login/register, customer account (overview, addresses, security), admin shell + dashboard, roles & permissions screen
- ✅ 66 backend tests + 7 Playwright E2E tests executed and passing (docs/TEST_REPORT.md)

## Phase 2 — Admin dashboard layout, permissions, company settings, user management ✅
- ✅ Staff management (Super Admin / delegated `admins.manage`): add, edit, change role, reset password, activate/deactivate, soft delete; sessions revoked on deactivation, role change and reset
- ✅ Safeguards: no self-lockout, at least one active Super Admin, delegated admins can't manage Super Admins
- ✅ Customer management (`customers.manage`): search, status and joined-date filters, sorting, detail with addresses, deactivate (with audited reason, signs customer out) / reactivate
- ✅ Settings registry (`core/settings_registry.py`): 33 typed settings in 7 groups, validated server-side (GSTIN check digit + state match, PAN-in-GSTIN, ranges, choices); forms rendered from API metadata
- ✅ Secure logo upload (content-sniffed PNG/JPG/WebP, 2 MB, random names, old file cleaned up) served from `/uploads`
- ✅ Audit log viewer (`audit.view`): action / module / date / actor filters, expandable before-and-after changes
- ✅ Reusable building blocks: `DataTable` (search, filters, sort, pagination, skeletons, empty/error states, expandable rows), `useListQuery`, `useApiQuery`, `ConfirmDialog`, `Dialog`, `Switch`, `NativeSelect`, `Textarea`, `StatusBadge`, `RequirePermission`
- ✅ Permission-aware admin navigation; registration settings reflected on the sign-up page
- ✅ Migration `0002` (list indexes); `alembic check` clean
- ✅ 132 backend tests + 11 Playwright E2E tests executed and passing (docs/TEST_REPORT.md)

## Phase 3 — Categories, brands, products, images, pricing ✅
- ✅ Two-level categories (default GST rate and HSN per category, image, ordering, active flag) and brands (logo); safe deletes
- ✅ Products with variants (size/colour/weight… attributes), SKU, GS1-validated barcode, product code, HSN, GST rate, GST-inclusive/exclusive flag, unit, weight, dimensions, status, featured, minimum stock
- ✅ Independent purchase cost / sale value / MRP per variant with full **price history** (one current row; DB CHECK sale ≤ MRP)
- ✅ MRP ceiling (Legal Metrology) enforced for GST-exclusive prices; GST rate changes re-validated against MRP
- ✅ Purchase cost and margin only for `products.view_cost` (read and write)
- ✅ Pure Decimal GST helpers (`app/pricing/gst.py`) and a server-side price preview used live by the product form
- ✅ Opening stock posted to the `stock_transactions` ledger; `product_stock` per variant (Phase 4 builds on these)
- ✅ Product images: multi-upload, re-encoded to WebP with thumbnails, EXIF/GPS stripped, primary/reorder/alt text/variant link; storage behind a swappable interface (local disk default)
- ✅ Configurable from settings: allowed GST rates (GST 2.0 defaults), units, low-stock default, max images
- ✅ Admin screens: category tree, brands, product list (search/filters/sort/stock status), product editor with variants, images and price history
- ✅ Migration `0003`; 216 backend tests + 14 E2E tests passing (docs/TEST_REPORT.md)

## Phase 4 — Suppliers, purchases, inventory ✅
- ✅ Suppliers with auto codes, GSTIN (checksum + state), payment terms, opening balance and a live balance (received − returned − paid)
- ✅ Purchase orders: draft → placed → partly received → received / closed / cancelled; GST per line with CGST+SGST (same state) or IGST (other state), all calculated on the server (live preview while editing)
- ✅ Goods receipts (GRN) saved as drafts and **only add stock when confirmed**; re-validated under lock; optional update of product purchase cost (kept in price history)
- ✅ Supplier payments against received value (or as advances), with references for bank/UPI/cheque
- ✅ Purchase returns (debit notes) valued at actual received cost, reducing stock and the amount owed, all-or-nothing
- ✅ Stock adjustments with reasons (damaged, expired, lost, found, count correction, other); never below zero or reserved stock
- ✅ One `stock_service` for every stock change: row locks, immutable ledger row, **weighted average cost** for valuation
- ✅ Gap-free, concurrency-safe document numbers per Indian financial year (PO/GRN/PAY/PRN)
- ✅ Inventory screen (status, filters, valuation for cost-authorised staff), stock ledger, dashboard low/out-of-stock alert
- ✅ Migration `0004`; 255 backend tests + 16 E2E tests passing (docs/TEST_REPORT.md)

## Phase 5 — Membership plans, membership pricing, popup ✅
- ✅ Plans: fee (GST-inclusive, rate from Settings), duration, default discount (% or ₹ per item), optional max saving per order, rank (tiers), availability dates, renewal window, eligibility (min orders / spend / mobile number), benefits, badge colour, recommended flag
- ✅ Member pricing rules per plan: category, subcategory and product (SKU) rules; most specific wins; "member price" rules must be below the sale value; MRP never changes; all prices computed on the server
- ✅ Product editor shows what members of each active plan pay (incl. GST) and which rule applies
- ✅ Customer memberships: join, renew (starts when the current period ends), upgrade with prorated credit, cancel own pending request; every membership stores a snapshot of the plan's fee and discount
- ✅ Payment: requests wait for staff to **record the payment received at the counter** (amount must match; reference required except cash); free plans activate immediately. Online payment arrives with Razorpay in Phase 8
- ✅ Staff: members list (search, status and plan filters), activate, cancel with refund (prorated suggestion, capped at amount paid), grant complimentary memberships; every action audited
- ✅ Membership popup after sign-in: promo / member / expiring-soon modes, themes, frequency (once per sign-in / day / week), all from Settings
- ✅ Public `/membership` plans page and customer `/account/membership`
- ✅ Optional demo plans: `python -m app.seeds.seed --demo-plans` (Silver 5 %, Gold 10 %, Platinum 15 %)
- ✅ Migration `0005`; 289 backend tests + 17 E2E tests passing (docs/TEST_REPORT.md)
- ⏭ Member prices reach the cart and orders (with the order snapshot) in Phase 8; the pricing engine applies them, with vouchers, since Phase 6

## Phase 6 — GST engine, vouchers, price calculation engine ✅
- ✅ Price calculation engine (`app/pricing/engine.py`): pure Decimal function following the spec's order — MRP → sale value → membership discount (with per-order cap) → voucher eligibility → voucher discount → GST → shipping → final payable; versioned (`engine_version`) for order snapshots
- ✅ GST: inclusive (extracted) and exclusive (added), CGST + SGST vs IGST from the place of supply, paisa-exact splits, MRP guard (blocks checkout when "Block sales above MRP" is on), optional round-off, GST on shipping (highest rate / fixed / none)
- ✅ Stacking policy from Settings: vouchers on top of membership, or — when a voucher or the store forbids it — best for customer / voucher replaces / reject voucher; membership + voucher never exceed the sale value
- ✅ Vouchers: percentage (with optional max), fixed and free-shipping; minimum purchase; start/expiry dates (IST); total and per-customer limits; first-order; members-only; specific plans, products and categories; can-combine flag; active flag; "show in My coupons"
- ✅ Backend-only validation with clear reasons (invalid, expired, not started, used up, already used, members only, wrong plan, first order, minimum not met, no eligible items)
- ✅ Concurrency-safe redemption and release for checkout (row lock + conditional update; tested with 12 parallel customers)
- ✅ `POST /pricing/quote` (shop, works signed out) and `POST /admin/pricing/quote` (staff, as any customer / delivery state); every price shown comes from these
- ✅ Shipping settings: flat charge and free-shipping threshold (GST-inclusive)
- ✅ Admin: voucher list (status filters, usage), voucher editor (products, categories, plans), usage history, soft delete; **Price calculator** for staff
- ✅ Customer: **My coupons** with copy-code and why a coupon can't be used yet
- ✅ Reusable `PriceBreakdown` component (cart and checkout will use it in Phase 8)
- ✅ Migration `0006`; 337 backend tests + 19 E2E tests passing (docs/TEST_REPORT.md)
- ⏭ Recording voucher use and storing the price snapshot happen inside the order transaction (Phase 8)

## Phase 7 — Storefront, search, filters, product details, wishlist ✅
- ✅ Store layout: header with live search suggestions, category menu (and a phone menu), wishlist/compare counts, footer with info pages and contact details
- ✅ Homepage: rotating hero banners (or the headline from Settings), offer tiles, category tiles, featured products, membership section, new arrivals, recently viewed
- ✅ Shop, category and search pages: filters (category/subcategory, brand, price incl. GST, in stock, rating) with counts, 8 sort orders, pagination; filters live in the URL; filters dialog on phones
- ✅ Product cards: image, name, brand, price incl. GST, MRP struck through, % off, member price (yours, or "Gold members pay ₹X"), stock, rating, wishlist heart, compare
- ✅ Product details: gallery, options with their own price and stock, GST breakdown, every plan's member price, specifications, related products, reviews
- ✅ Ratings and reviews: one per customer per product, moderation queue (publish / reject with reason / delete), rating kept on the product; on/off and "needs approval" in Settings
- ✅ Wishlist (account), recently viewed (account for customers, browser for guests), product comparison (up to 4)
- ✅ Storefront admin (`content.manage`): banners with schedule and image, website pages (About, Contact, Privacy, Terms, Returns) with live preview, review moderation
- ✅ Storefront settings: headline, membership section, member prices on cards, out-of-stock listing, "Only N left" threshold, page size, reviews
- ✅ Optional demo catalogue: `python -m app.seeds.demo_catalog` (19 products with images, reviews, banners)
- ✅ Migration `0007`; 354 backend tests + 22 E2E tests passing (docs/TEST_REPORT.md)
- ✅ Add to cart and Buy now went live in Phase 8

## Phase 8 — Cart, checkout, Razorpay, order management ✅
- ✅ Cart: add / change quantity / remove from product pages, cards and the cart page; header count; guests keep a browser cart that moves into their account at sign-in; vouchers applied in the cart; every figure (MRP, sale value, member discount, voucher, GST, shipping, total payable) priced by the server
- ✅ Checkout: choose or add a delivery address, home delivery or free store pickup, pay online or cash on delivery (limit from Settings), full price breakdown with CGST + SGST or IGST for the address, note for the store; the order is re-priced and stock re-checked under lock when placed — a changed total stops the order and shows the new one
- ✅ Payments: Razorpay (UPI, cards, net banking, wallets) via checkout.js; server-side signature check **and** fetch from Razorpay before anything is marked paid; signed, de-duplicated webhooks (`/api/v1/payments/webhook/razorpay`); failed payments recorded and retryable; unpaid orders cancelled after the payment window (Settings, default 30 min) with stock and voucher given back; a test gateway for development when no keys are set
- ✅ Stock: COD deducts at once; online orders reserve stock until paid (nobody else can buy it meanwhile)
- ✅ Orders: complete pricing snapshot per order; 10 statuses; customer My orders with tracker, status history, pay now, cancel (before processing), order statistics and payment history; order confirmation page
- ✅ Admin: orders list with search and filters (date, customer, payment status, status, method, needs attention), order detail with status updates (+ notes), cancel (auto-refund of online payments), partial/full refunds (gateway, or recorded cash/UPI/bank for COD), cost and profit for `products.view_cost`; payments list; dashboard counters
- ✅ Memberships can now be paid online from the customer's membership page
- ✅ Scheduled job: `python -m app.jobs.expire_orders` (run every few minutes; the same check also runs on use)
- ✅ Migration `0008`; 380 backend tests + 25 E2E tests passing (docs/TEST_REPORT.md)
- ⚠️ Not tested against Razorpay's live servers (no keys / no network here): tested with a mock of Razorpay's API and the built-in test gateway. Do one real test-mode payment, refund and webhook before go-live
- ✅ GST invoices, returns and shipment tracking followed in Phase 9

## Phase 9 — Invoices, returns, refunds, shipping ✅
- ✅ Delivery methods (Shipping → Delivery methods): name, charge incl. GST, free-delivery threshold, delivery time, COD allowed, default, active; customers choose at checkout; the old single shipping charge became "Standard delivery" with the store's existing values
- ✅ PIN codes: optional "deliver only to listed PIN codes" (Settings → Shipping); per-PIN COD and extra delivery days; bulk paste; PIN check on product pages; delivery estimate at checkout and on the order
- ✅ Delivery partners with tracking-link templates; staff ship packed orders with partner + tracking number (+ expected date); delivery updates (in transit, out for delivery, attempt failed, delivered, returned to sender) move the order; delivered collects COD; returned-to-sender cancels, restocks, refunds and credits
- ✅ GST tax invoices: issued automatically at dispatch (or at confirmation — Settings → Invoices), gap-free numbers per financial year, seller and buyer (incl. customer GSTIN) frozen, item and delivery lines, CGST + SGST or IGST, HSN-wise tax summary, amount in words; A4 PDF with ₹ (bundled DejaVu font); "issue now" for staff
- ✅ Credit notes for returns, for cancellations after invoicing and for returned-to-sender; always exact shares of the invoice (never more in total)
- ✅ Returns: customers request from delivered orders within the return window (Settings → Returns, default 7 days; per-product "can be returned"); staff approve / reject → receive (resaleable back into stock, damaged not) → refund (gateway for online, recorded UPI/bank/cash for COD); refund calculated from the order, delivery charge refunded on full returns (setting); order becomes Returned
- ✅ Customer: tracking on the order page, Invoices page (PDF downloads), Returns page; staff: Returns, Invoices register with GST totals, Shipping (shipments, methods, PIN codes, partners, report with partner performance and delivery charges collected)
- ✅ "Verified purchase" on reviews once an order with the product is delivered
- ✅ Migration `0009`; 395 backend tests + 28 E2E tests passing (docs/TEST_REPORT.md)
- ⚠️ No courier API connected: tracking updates are entered by staff (the tracking link opens the partner's site). Have your CA review one invoice and one credit note before go-live
## Phase 10 — Reports, analytics, notifications, settings ✅
- ✅ Admin dashboard: 14 figures (total, today's and this month's sales, total and pending orders, customers, active members, membership revenue, products, low/out of stock, total purchases, GST collected, total discounts, estimated gross profit) linked to their reports; charts for sales over 30 days, orders by status, top products and sales by category (plain SVG, no chart library). Each figure is shown only to roles allowed to see it
- ✅ Reports (Sales → Reports): sales by day/month/year; product-, category- and customer-wise sales (net of returns); membership sales; voucher usage; GST (rate-wise, HSN, B2B, B2C by state, membership fees, input GST on purchases, estimated net payable); purchases per supplier; inventory (stock now + movements in the period); profit & loss (gross). Period shortcuts include the Indian financial year
- ✅ Exports of every report as PDF (A4, landscape when wide), Excel (real numbers with ₹ formats, one sheet per section) and CSV (opens correctly in Excel). All figures come from the server
- ✅ Purchase value, cost, profit and P&L need the separate `reports.profit` permission (API, exports and dashboard); Admins get `reports.view` only by default
- ✅ Sales with no recorded purchase cost are flagged in P&L and product reports (their profit would otherwise look too high)
- ✅ Notifications for all 10 events: registration, membership purchase, membership expiring soon, membership expired, order confirmation, payment confirmation, shipped, delivered, cancelled, refund. Each event can go in-app, by email and by SMS; every message is an editable template (placeholders checked) with on/off switches and "send test"
- ✅ Reliable sending: messages are queued in the same database transaction as the event (nothing goes out for an order that failed), then sent by a background job with retries (1, 5, 15, 60, 180 min) and a delivery log with retry / "send now"
- ✅ Providers: SMTP email; Twilio or MSG91 SMS (MSG91 uses your DLT template IDs). The console provider (default) prints messages for development
- ✅ Promotional offers: audience (all / members / non-members / one plan), in-app + email + SMS; email and SMS go only to customers who opted in, and every promotional email carries an unsubscribe note
- ✅ Customer: "Send me offers" at sign-up; Notifications page (unread/all, mark read, open the order) and offer preferences; a bell with the unread count in the store header and account
- ✅ Settings → Notifications (email on/off, SMS on/off, sender name, reply-to, days before expiry to remind)
- ✅ Bug fixed while building this phase: downloads now keep the server's file name (CORS now exposes `Content-Disposition`), which also affects invoice PDFs
- ✅ Migration `0010`; 416 backend tests + 31 E2E tests passing (docs/TEST_REPORT.md)
- ⚠️ Not sent through real providers: email and SMS were tested with the console/in-memory providers and mocked Twilio/MSG91 HTTP calls. Send one real email and one real SMS from Notifications → "send test" after adding your keys
- ⚠️ Schedule `python -m app.jobs.notifications` every minute (cron, or `--loop` under a process manager). Without it, emails and SMS wait in the queue (in-app messages appear immediately)

## Phase 11 — Full backend, frontend & E2E testing ✅
- ✅ Coverage measured: **all 220 API routes** are called by the tests (a route recorder in the test harness found 9 untested ones, now covered); **96 %** of backend code lines (pytest-cov, excluding demo seed scripts)
- ✅ Security sweep generated from the app's own route list: every private route refuses guests (401), every admin route refuses customers and staff without permissions (403), every customer route refuses staff; IDOR sweep (one customer can't read or change another's address, order, return, invoice, membership or payment); hostile search text, mass assignment, markup in names, email header injection
- ✅ Transaction rollback tests: a crash just before saving an order, goods receipt, membership activation or cancellation, and a gateway refusal during a refund, leave nothing behind (stock, ledger, voucher use, document numbers, invoices, messages)
- ✅ Spec scenarios through the real API: 12 % and 28 % GST (when allowed in Settings), a membership discount changed after an order (order, invoice and refunds keep the original), stock ledger always adds up to stock on hand after every kind of movement
- ✅ The spec's 16-step end-to-end test as one browser test (`journey.spec.mjs`): admin creates product and plan → customer registers, signs in → popup → buys membership online → member price → voucher → GST → pays → order → stock reduced → invoice → admin order → reports
- ✅ Every page crawled as staff, customer and guest on desktop and phone: no JavaScript or console errors, no server errors, a heading on every page, nothing wider than a phone screen
- ✅ Error and loading states: skeletons while slow, server error with "Try again" that recovers, offline message, server validation on the right field, dialogs close on Escape/Cancel without acting, branded 404 page, ended session → sign-in, sign-in returns to the page asked for
- ✅ Defects found and fixed (details in TEST_REPORT): members saw guest prices after reloading a store page; the membership popup never reappeared after signing out and in again ("once per sign-in"); the category bar pushed the page sideways with long names; several admin pages were wider than a phone; spreadsheet formulas in customer names went into CSV/Excel exports unescaped; unexpected errors returned plain text instead of JSON; a line break in an email subject could crash the email provider; guests' browsers made a pointless sign-in check (and logged a 401) on every page; no custom 404 page; the home page had no main heading when banners were shown
- ✅ 654 backend tests + 46 E2E tests passing (docs/TEST_REPORT.md)
- ⚠️ Still not tested live: Razorpay, SMTP, MSG91/Twilio (no accounts or network here) — mocked at the HTTP level; see Open decisions 4 and 9

## Phase 12 — Security review, optimisation, deployment ✅
- ✅ **Dependency audit:**
  - Exact versions are pinned in `backend/requirements.lock`, with ranges in `requirements.txt` and test tools in `requirements-dev.txt`.
  - `pip-audit` on the lock found Pillow 12.3 (about 20 image-decoder advisories) and opentelemetry-api 1.45.0 (2 CVEs); both were upgraded.
  - Final: no known vulnerabilities. `npm audit`: 0. `bandit`: no medium- or high-severity issues.
- ✅ **Uploads** open with only the PNG, JPEG and WebP decoders, so other image formats never reach a decoder.
- ✅ **Production start-up guard:** the API refuses to start, listing every problem, with a weak JWT secret, the test gateway or missing Razorpay keys, non-secure cookies, http/localhost CORS origins, an http site URL, the sample DB password, or (on a fresh database) the sample super-admin password.
- ✅ **Per-account lockout** after 10 wrong passwords in 15 minutes (configurable), on top of the per-IP limits. Rate-limited answers are JSON with `Retry-After`.
- ✅ **Headers:**
  - API: HSTS (production), Permissions-Policy, `no-store`; uploads are immutable-cached and served under `default-src 'none'`.
  - Web: CSP, `X-Frame-Options DENY`, nosniff, Referrer-Policy, no `X-Powered-By`.
  - Swagger can be turned off (`DOCS_ENABLED`, off in the production example).
- ✅ **Compression:** JSON is gzipped, except `/auth` answers (tokens; BREACH). nginx compresses pages: the home page goes from 15.6 to 3.7 KB.
- ✅ **No more N+1 queries:** `test_query_counts.py` checks 27 endpoints at two data sizes. Fixing the cart took it from 42 to 22 queries.
- ✅ **Performance on a year of data** (21,900 orders, 82,855 lines, `scripts/perf_seed.py` + `scripts/bench.py`):
  - Reports aggregate in MySQL, with covering indexes (migration `0011`).
  - Yearly product/category reports: 5.1–5.2 s → 0.6–0.8 s. GST: 1.7 → 0.29 s. Excel export: 5.4 → 0.9 s.
  - Orders list: 188 → 32 ms. Invoices: 192 → 26 ms. Payments: 87 → 15 ms. Dashboard: 347 → 157 ms.
- ✅ **Deployment:**
  - Dockerfiles (non-root) and Docker Compose with MySQL, API, worker, web and nginx (TLS, HTTP→HTTPS, HSTS, gzip, per-IP limit, upload cap).
  - The entrypoint migrates and seeds on start. One worker process (`app.jobs.worker`) runs both scheduled jobs.
  - Backup/restore scripts with checksums, `.env.production.example`, and `docs/DEPLOYMENT.md`.
- ✅ **Post-deploy smoke test** `frontend/scripts/prod-smoke.mjs`: 20 read-only checks, or 32 with `--write` on staging.
- ✅ **Production rehearsal:** the same stack ran without containers, with production settings and TLS through the real nginx config.
  - Smoke test: 32/32.
  - Spoofed `X-Forwarded-For` headers could not dodge the limit (blocked after 10).
  - Backup → drop the database and wipe the uploads → restore: identical data; a tampered backup was refused.
- ✅ **Defects fixed** (details in TEST_REPORT):
  - `httpx` was missing from the runtime requirements, so production would have crashed on its first start;
  - checkout left customers on an empty page when the payment gateway was unreachable;
  - the comma-separated `CORS_ORIGINS` format crashed start-up;
  - slow yearly reports;
  - list counts joined tables they didn't need.
- ✅ 674 backend tests + 47 E2E tests passing (E2E twice in a row on the final code) (docs/TEST_REPORT.md).
- ⚠️ **Docker images not built here:** every container registry is blocked from this sandbox. Run `docker compose up -d --build` on the server once, then the smoke test (DEPLOYMENT.md).
- ⚠️ **Orders text search** got slower (115 → 189 ms on a no-match search across 21,900 orders), a trade-off of the new date index (see TEST_REPORT).

## After delivery: fixes from first use (Nov 2026)
- ✅ **Custom roles.** The Super Admin can now create roles such as "Purchase" or "Accounts" (Roles & permissions → New role, with ready-made starting points), choose their permissions, rename them and delete unused ones. Any role except Customer counts as staff. The Staff screen offers every role. Before this, only the three built-in roles existed, and staff with any other role were turned away from the admin panel.
- ✅ **GSTIN messages say exactly what is wrong** (length, state code, PAN part, 13th character, the 14th character must be Z, check digit), in the form and on the server. The example in the old message had a wrong check digit. Lower-case input is accepted and stored in capitals. The error no longer shows in capitals.
- ✅ **Dashboard for limited roles:** empty menu headings are hidden, "Your access" shows the role's real name, and the leftover "Build progress" card from development is gone.
- ✅ **Demo catalogue works on Windows.** It used a Linux-only font path; it now uses the fonts bundled with the app.
- ✅ Tests: backend 686 (+12 for custom roles and GSTIN); browser: new `custom-roles.spec.mjs` plus the role, staff, supplier, purchasing, crawl and error-state suites re-run.

## Before go-live (checklist)
1. Fill in `deploy/.env` from `.env.production.example`, get a TLS certificate, then `docker compose up -d --build` (DEPLOYMENT.md §1).
2. Run `node frontend/scripts/prod-smoke.mjs --write` against a staging copy, then the read-only run against production.
3. With Razorpay **test** keys, make one payment, one refund and one webhook delivery. Then switch to live keys.
4. Send one real email and one SMS with "send test" (Notifications → Messages).
5. Schedule `deploy/scripts/backup.sh` nightly, copy backups off the server, and try one restore on a spare machine.
6. Have your CA review one invoice, one credit note and one month's GST report.

## Open decisions for the business owner
0. Memberships: decide your real plans (or start from the demo ones), and whether minimum-order / minimum-spend eligibility should count only delivered orders (assumed) once orders exist.
1. Confirm with your CA: shipping-charge GST treatment and invoice round-off (defaults in ARCHITECTURE.md §1).
2. Enter the company GSTIN and registered state in Admin → Settings → Company information. The registered state decides CGST + SGST vs IGST on every order (default: Karnataka, 29).
3. Shipping: "Standard delivery" is ₹40 per order (incl. GST), free from ₹499 — change or add methods in Shipping → Delivery methods; add your delivery partners (with their tracking links) in Shipping → Delivery partners before shipping orders.
4. Email and SMS: set `EMAIL_BACKEND=smtp` with your SMTP details (or SES SMTP), and `SMS_BACKEND=msg91` (`MSG91_AUTH_KEY`) or `twilio` (`TWILIO_*`). For Indian SMS, register your sender ID and each template on DLT, then paste the DLT template IDs into Notifications → Messages. Turn SMS on in Settings → Notifications. Set `PUBLIC_SITE_URL` so links in messages point to your site.
5. Image storage: local disk is the default (Phase 3). Say if you want an S3-compatible bucket instead; only `LocalStorage` needs replacing.
6. Website pages start with placeholder text (About, Contact, Privacy, Terms, Returns). Replace it in Admin → Storefront → Website pages, and have the policy pages checked by your lawyer.
7. Existing installations: grant the new `content.manage` permission to Admins in Roles & permissions if they should manage banners, pages and reviews (new installations give it by default).
8. Allowed GST rates default to the GST 2.0 slabs (0, 0.25, 3, 5, 18, 40). Add 12 or 28 in Settings → Tax if any of your products still need them.
9. Razorpay: create test and live keys (Dashboard → Settings → API keys), set `PAYMENT_GATEWAY=razorpay`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and add a webhook to `https://<your-api>/api/v1/payments/webhook/razorpay` (events: payment.captured, payment.failed, order.paid, refund.processed, refund.failed) with `RAZORPAY_WEBHOOK_SECRET`. Enable auto-capture in Razorpay (the server also captures authorised payments itself).
10. Payment window (30 min) and COD limit (₹5,000) defaults — change in Settings → Payments. Customers can cancel only before an order is being processed; say if you want a different rule.
11. Invoices: confirm with your CA whether to issue at dispatch (default) or at confirmation, and the HSN/SAC to print for delivery charges (currently left blank on the delivery line). Add your terms and footer in Settings → Invoices; existing invoices keep the text they were issued with.
12. Returns: 7-day window and refunding the delivery charge on full returns are defaults (Settings → Returns). Mark items like perishables as "can't be returned" on the product.
13. Notifications: review the message texts (Notifications & offers → Messages). SMS starts off for welcome, payment and membership-expired messages to save cost; switch them on if you want them. Expiry reminders go 7 days before (Settings → Notifications).
14. Reports: the P&L is gross profit (no rent, salaries or other expenses are recorded). The GST report is a working summary — have your CA reconcile it with GSTR-1/3B. Give `reports.profit` only to people who should see costs and margins.
