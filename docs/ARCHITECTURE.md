# E-Commerce Management System — Architecture & Design

Version 2.0 · updated after Phase 12 (final) · Stack: Next.js (App Router, JSX) + FastAPI + SQLAlchemy 2 + MySQL 8 + Alembic · deployed with Docker Compose behind nginx

---

## 1. Requirements analysis (summary)

| Area | What it really needs | Hard rules carried into the design |
|---|---|---|
| Auth & roles | 3 roles (Super Admin, Admin, Customer) + fine-grained permissions so "authorized admins" can be defined (e.g. who sees purchase cost) | JWT access + rotating refresh tokens, server-side revocation, RBAC on every admin route, customers scoped to their own rows |
| Catalogue | Products, variants, images, categories (2 levels), brands, HSN, GST rate | Purchase cost, sale value and MRP stored independently; MRP never overwritten |
| Pricing engine | MRP → sale value → membership discount → voucher → GST → payable | Backend only, `Decimal` only, GST-inclusive/exclusive, CGST+SGST vs IGST, MRP ceiling, stacking policy, immutable order snapshots |
| Membership | Plans, fees, durations, per-plan/per-category/per-product discounts, popup, renewals, upgrades | No hardcoded discounts; all from DB; history preserved |
| Vouchers | Code rules, limits, eligibility, first-order, member-only, free-shipping | Validated server-side, usage counted inside the order transaction |
| Purchases & inventory | Suppliers, POs, GRN (receipt), supplier payments, returns, stock ledger | Every stock change is a `stock_transactions` row written in the same DB transaction as the business event |
| Orders, payments, shipping | Full status machine, Razorpay, COD, webhooks, refunds, shipments | Never trust the frontend for "paid"; signature + webhook verification; idempotent webhook handling |
| Invoices & GST | Tax invoices, credit notes, HSN summary, GSTIN | Sequential, gap-free invoice numbers per financial year; generated from the snapshot |
| Reports | Sales, GST, purchase, inventory, P&L, membership, vouchers; PDF/XLSX/CSV | Profit/cost data behind `reports.profit` / `products.view_cost` permissions |
| Settings | Company, tax, shipping, popup, notification, invoice, regional | Key/value `system_settings` with typed values, cached, audit logged |

### Legal/tax assumptions (to confirm with your CA)
1. **Legal Metrology (Packaged Commodities) Rules:** MRP is inclusive of all taxes and the customer may never be charged more than MRP for a packaged item. The engine therefore enforces `final_unit_payable ≤ MRP` and blocks the sale (and warns at product save time) if a GST-exclusive sale value + GST would cross MRP.
2. **GST rates:** since 22 Sep 2025 (GST 2.0) the main slabs are 0 %, 5 %, 18 % and 40 % (plus 0.25 % / 3 % special rates); 12 % and 28 % were removed for most goods. The allowed list is an admin setting, not code.
3. **Discounts before/at time of supply that appear on the invoice reduce the taxable value** (CGST Act s.15(3)(a)). Membership and voucher discounts are therefore applied *before* GST.
4. **Place of supply** for goods = delivery address state. Same state as company GSTIN state → CGST + SGST (rate/2 each); otherwise IGST.
5. **Shipping charges** are treated as part of a composite supply and taxed at a configurable rate (default: highest GST rate in the order). Stored as a separate invoice line.
6. **Rounding:** each line is computed at full precision and rounded to 2 dp with `ROUND_HALF_UP`; CGST is rounded and SGST = total GST − CGST so the halves always add up. Optional invoice round-off to the nearest rupee is a setting and appears as a separate "Round off" line.

---

## 2. System architecture

```
 Browser ──HTTPS──► nginx (TLS, HSTS, gzip, per-IP limit) ──► /api, /uploads, /docs → API     everything else → Next.js
                                                                    worker: notifications (30 s) + expire unpaid orders (5 min)
┌──────────────────────────────┐        HTTPS / JSON        ┌───────────────────────────────┐
│ Next.js 16 (App Router, JSX) │ ─────────────────────────► │ FastAPI  /api/v1              │
│  • (store) storefront        │   Bearer access token       │  routers → services → repos   │
│  • /account customer area    │   httpOnly refresh cookie   │  Pydantic validation          │
│  • /admin dashboard          │ ◄───────────────────────── │  RBAC dependencies            │
│  Axios client + refresh      │                            │  Pricing engine (Decimal)     │
└──────────────────────────────┘                            └──────────────┬────────────────┘
                                                                           │ SQLAlchemy 2 (PyMySQL)
          Razorpay ──webhook──► /api/v1/payments/webhook/razorpay           ▼
          SMTP / SMS provider ◄── notification service             MySQL 8 (InnoDB, utf8mb4)
          Local / S3 storage  ◄── upload service                   Alembic migrations
```

**Backend layering**
- `api/v1/endpoints/*` – thin HTTP handlers: parse, authorize, call a service, return a schema.
- `services/*` – business logic and transaction boundaries (`with db.begin()` for money/stock).
- `models/*` – SQLAlchemy ORM; `schemas/*` – Pydantic request/response models.
- `core/*` – config, security (hashing, JWT), database session, permissions, rate limiting.
- `pricing/` – pure, side-effect-free functions taking `Decimal` inputs (`gst.py`, `membership.py`, `engine.py`); unit-testable without a DB.

**Frontend layering**
- `lib/api.js` – one Axios instance; attaches the access token, transparently refreshes on 401, retries once.
- `services/*.service.js` – one file per backend resource (reusable API services).
- `context/AuthContext.jsx` – current user, login/logout/register, role helpers.
- `components/ui/*` – shadcn components; `components/shared/*` – app-level reusable pieces (DataTable, PageHeader, EmptyState, ConfirmDialog, PriceBreakdown…).
- Route groups: `app/(auth)`, `app/(store)` (home, shop, category, search, product, wishlist, compare, membership, info pages), `app/account`, `app/admin`.
- `components/store/*` – storefront pieces (StoreProvider, header with search suggestions, ProductCard / PriceBlock, ProductListing with URL filters, recently viewed, safe Markdown).
- The frontend only **displays** prices returned by the backend; it never computes money.

---

## 3. Project structure

```
ecommerce/
├── backend/
│   ├── app/
│   │   ├── main.py                 # app factory, CORS, rate limiting, routers, error handlers
│   │   ├── core/                   # config.py, database.py, security.py, deps.py, permissions.py, rate_limit.py
│   │   ├── models/                 # base.py (mixins, Money type), user.py, settings.py, ... one file per domain
│   │   ├── schemas/                # Pydantic models per domain
│   │   ├── services/               # auth_service.py, audit_service.py, ... per domain
│   │   ├── api/v1/endpoints/       # auth.py, users.py, addresses.py, roles.py, health.py, ...
│   │   ├── notifications/          # event defaults (templates) and email/SMS providers
│   │   ├── jobs/                   # expire_orders.py, notifications.py, worker.py (runs both on a schedule)
│   │   └── seeds/seed.py           # roles, permissions, super admin, default settings (idempotent)
│   ├── alembic/ + alembic.ini      # migrations (one revision per phase, head 0011)
│   ├── tests/                      # pytest + httpx, runs against a real MySQL test DB
│   ├── scripts/                    # perf_seed.py (large dataset), bench.py (timings + query counts)
│   ├── docker/entrypoint.sh        # wait for DB → migrate + seed (api only) → exec
│   ├── Dockerfile                  # python:3.13-slim, non-root, installs requirements.lock
│   ├── requirements.txt / requirements.lock / requirements-dev.txt   # ranges / exact audited pins / test tools
│   └── .env.example
├── frontend/
│   ├── app/                        # (auth)/login, (auth)/register, account, admin, (store) ...
│   ├── components/ui | shared | layout
│   ├── context/  lib/  services/
│   ├── e2e/                        # Playwright specs
│   ├── scripts/prod-smoke.mjs      # post-deploy smoke test (read-only, or --write on staging)
│   ├── Dockerfile                  # node:22-slim, multi-stage, non-root; NEXT_PUBLIC_API_URL is a build arg
│   └── .env.local.example
├── deploy/
│   ├── docker-compose.yml          # db · api · worker · web · nginx (only nginx published)
│   ├── nginx/templates/default.conf.template
│   ├── scripts/backup.sh · restore.sh
│   └── .env.production.example
└── docs/  ARCHITECTURE.md · PROGRESS.md · TEST_REPORT.md · DEPLOYMENT.md
```

---

## 4. Database design (MySQL 8, InnoDB, utf8mb4)

Conventions: `BIGINT UNSIGNED` PKs (`id`), `created_at`/`updated_at` on every table, money = `DECIMAL(14,2)`, rates = `DECIMAL(5,2)`, quantities = `DECIMAL(12,3)` where fractional units are allowed (kg/litre) else `INT`. Soft delete (`deleted_at`) on catalogue and customer-facing master data; hard delete is forbidden for anything referenced by orders. FK delete policies: **RESTRICT** for financial history, **CASCADE** only for pure children (images, cart items, role_permissions), **SET NULL** for optional references.

### 4.1 Authentication & administration
| Table | Key columns | Constraints / indexes |
|---|---|---|
| `roles` | id, code (`super_admin`,`admin`,`customer`), name, description, is_system | UQ(code) |
| `permissions` | id, code (e.g. `products.manage`, `products.view_cost`), module, description | UQ(code), IX(module) |
| `role_permissions` | role_id, permission_id | PK(role_id, permission_id); FK CASCADE both |
| `users` | id, role_id, full_name, email, phone, password_hash, is_active, is_email_verified, is_phone_verified, gstin, last_login_at, token_version, deleted_at | UQ(email), UQ(phone), IX(role_id); FK role RESTRICT |
| `refresh_tokens` | id, user_id, jti, family_id, token_hash, expires_at, revoked_at, replaced_by, user_agent, ip | UQ(jti), IX(user_id), IX(family_id); FK user CASCADE |
| `user_addresses` | id, user_id, label, full_name, phone, line1, line2, landmark, city, state, state_code, pincode, country, is_default, deleted_at | IX(user_id), IX(pincode); FK user CASCADE |
| `audit_logs` | id, user_id, action, entity_type, entity_id, old_values JSON, new_values JSON, ip, user_agent | IX(entity_type, entity_id), IX(user_id), IX(created_at); FK user SET NULL |
| `system_settings` | id, group, key, value JSON, value_type, is_public, description | UQ(group, key). Keys, types, limits and labels are declared once in `app/core/settings_registry.py`; the API rejects unknown keys and the admin UI renders its forms from that metadata |

### 4.2 Catalogue & inventory
| Table | Key columns | Notes |
|---|---|---|
| `categories` | id, parent_id, name, slug, image, sort_order, is_active, default_gst_rate, default_hsn | UQ(slug); self-FK SET NULL → category + subcategory |
| `brands` | id, name, slug, logo, is_active | UQ(slug) |
| `products` | id, category_id, subcategory_id, brand_id, name, slug, product_code (SKU and barcode live on variants), description, hsn_code, gst_rate, price_includes_gst, unit, weight_grams, length/width/height_mm, status (`draft/active/inactive`), is_featured, has_variants, min_stock, deleted_at | UQ(slug), UQ(product_code), IX(category_id), IX(subcategory_id), IX(brand_id), IX(status, is_featured), IX(name). Soft delete keeps SKUs reserved |
| `product_variants` | id, product_id, sku, barcode, attributes JSON (`{"size":"M","colour":"Red"}`), is_default, is_active | UQ(sku); every product has ≥1 variant (a default one for simple products) so stock and price always hang off a variant |
| `product_prices` | id, variant_id, purchase_cost, sale_value, mrp, effective_from, effective_to, created_by | IX(variant_id, effective_from); history table — the row with `effective_to IS NULL` is current. CHECK(sale_value ≤ mrp) |
| `product_images` | id, product_id, variant_id NULL, url, thumb_url, alt_text, width, height, sort_order, is_primary | FK product CASCADE. Files are re-encoded to WebP (1600 px max + 400 px thumbnail) with metadata stripped |
| `product_stock` | variant_id PK, quantity, reserved_quantity, avg_cost (DECIMAL 14,4), created_at, updated_at | Row-locked (`SELECT … FOR UPDATE`, variant-id order) by `stock_service` for every change; `avg_cost` = weighted average cost used for valuation |
| `stock_transactions` | id, variant_id, type (`opening, purchase_receipt, purchase_return, adjustment_in, adjustment_out, sale, sale_return, cancellation`), reason, quantity (+/−), balance_after, unit_cost, reference_type, reference_id, note, created_by | IX(variant_id, created_at), IX(reference_type, reference_id) — the immutable stock ledger |

### 4.3 Membership & pricing
| Table | Key columns | Notes |
|---|---|---|
| `membership_plans` | id, code, name, description, fee (GST-inclusive), fee_gst_rate, duration_days, discount_type (`percentage/fixed`), discount_value, max_discount_per_order, status, available_from, available_to, renewable, renewal_window_days, rank, eligibility JSON (min_orders, min_lifetime_spend, requires_phone), benefits JSON, badge_color, is_recommended, sort_order, deleted_at | UQ(code); rank orders tiers (upgrade = higher rank) |
| `membership_category_discounts` | id, plan_id, category_id (category **or** subcategory), discount_type (`percentage/fixed`), discount_value | UQ(plan_id, category_id) |
| `membership_product_prices` | id, plan_id, variant_id, discount_type (`percentage/fixed/price`), discount_value | UQ(plan_id, variant_id). Most specific rule wins: **product › subcategory › category › plan default** |
| `customer_memberships` | id, number (MEM/FY/n), user_id, plan_id, kind (`new/renewal/upgrade/complimentary`), status (`pending/active/expired/cancelled/upgraded`), starts_at, ends_at, list_fee, credit_applied, amount_due, fee_taxable, fee_gst, amount_paid, plan_snapshot JSON, previous_id, payment_method, payment_reference, activated_by/at, cancelled_at, cancel_reason, refund_amount | IX(user_id, status, ends_at). The snapshot freezes fee and discount, so plan edits never change existing memberships |
| `membership_transactions` | id, customer_membership_id, type (`payment/refund`), amount, method, reference, note, created_by | one row per money movement |
| `coupons` | id, code (upper-case), description, discount_type (`percentage/fixed/free_shipping`), discount_value, max_discount, min_purchase, starts_on, expires_on (dates, inclusive, IST), usage_limit_total, usage_limit_per_customer, used_count, first_order_only, members_only, combinable_with_membership, is_active, show_to_customers, created_by, deleted_at | UQ(code) — soft-deleted codes stay reserved; CHECK(discount_value ≥ 0, used_count ≥ 0); IX(is_active, starts_on, expires_on) |
| `coupon_products` / `coupon_categories` / `coupon_membership_plans` | coupon_id + product / category (or subcategory) / plan id | composite PKs; empty sets = no restriction; any plan ⇒ members-only |
| `coupon_usage` | id, coupon_id, user_id, order_id, order_number, discount_amount, used_at, reversed_at | IX(coupon_id, user_id); UQ(coupon_id, order_id). Written by `coupon_service.redeem()` inside the order transaction (coupon row locked, then `used_count` incremented only while under the limit); `release()` gives a use back on cancellation. `order_id` → `orders.id` (FK added in Phase 8) |

### 4.4 Purchases
| Table | Key columns |
|---|---|
| `suppliers` | id, code (UQ, SUP-0001), name, contact_person, email, phone, gstin (UQ), state_code, address, city, pincode, payment_terms_days, opening_balance, notes, is_active, deleted_at |
| `purchase_orders` | id, po_number (UQ), supplier_id, status (`draft/ordered/partially_received/received/cancelled/closed`), order_date, expected_date, is_interstate, subtotal, discount_total, taxable_value, cgst, sgst, igst, total, notes, ordered_at, closed_at, created_by — received/returned/paid/outstanding are derived from receipts, returns and payments |
| `purchase_order_items` | id, purchase_order_id, variant_id, quantity_ordered, quantity_received, unit_cost, discount, gst_rate, taxable_value, tax_amount, line_total |
| `purchase_receipts` / `purchase_receipt_items` | GRN header (status draft/confirmed, supplier invoice no/date) + lines; only confirming writes `stock_transactions(purchase_receipt)`, updates `product_stock` and the PO line in one transaction |
| `document_sequences` | doc_type, financial_year, last_number | UQ(doc_type, financial_year); row created with `INSERT IGNORE` in its own transaction, then locked — gap-free numbers like `PO/2026-27/00001` |
| `supplier_payments` | id, payment_number (UQ), supplier_id, purchase_order_id NULL, amount, mode, reference_no, paid_on, notes, created_by |
| `purchase_returns` / `purchase_return_items` | debit-note style returns; reduce stock via `stock_transactions(purchase_return)` |

### 4.5 Sales (Phase 8–9)
| Table | Key columns / notes |
|---|---|
| `carts` / `cart_items` | one cart per customer (UQ user_id), coupon_code; items hold variant_id + quantity only (UQ cart+variant, CHECK quantity > 0) — **no prices**, every view is re-priced. Guests keep their cart in the browser (`store.cart`) and it is merged at sign-in |
| `orders` | order_number UQ (`ORD/2026-27/00001`), user_id, status, payment_status (`pending/failed/paid/cod_pending/partially_refunded/refunded/void`), payment_method (`online/cod`), shipping_method (`delivery/pickup`), shipping_address + contact JSON snapshots, place_of_supply, is_interstate, membership_snapshot JSON, coupon_id/code, **totals snapshot** (total_mrp, total_sale_value, membership_discount, voucher_discount, taxable_value, cgst, sgst, igst, total_gst, shipping_charge/discount/total, round_off, grand_total), amount_paid, amount_refunded, pricing_snapshot JSON (full engine output) + engine_version, stock_state (`reserved/deducted/released/restored`), payment_due_by, placed/confirmed/delivered/cancelled_at, cancel_reason, cancelled_by, needs_attention |
| `order_items` | variant/product ids + name, variant, SKU, HSN, unit, image snapshot; quantity, unit_mrp, unit_sale_value, **unit_purchase_cost** (average cost at sale, for profit; staff with `products.view_cost` only), gst_rate, price_includes_gst, membership_discount (+ rule source), voucher_discount, taxable_value, cgst, sgst, igst, gst_amount, line_total |
| `order_status_history` | order_id, from_status, to_status, note, actor_type (`customer/staff/gateway/system`), changed_by, created_at |
| `payments` | order_id **xor** customer_membership_id (CHECK), user_id, gateway (`razorpay/fake/cod`), method, gateway_order_id UQ, gateway_payment_id UQ, amount, status (`created/captured/failed`), failure_reason, reference, raw JSON, verified_at, verified_via (`checkout/webhook/staff`) |
| `refunds` | payment_id, order_id, amount, gateway_refund_id UQ, status (`pending/processed/failed`), method (`gateway/cash/upi/bank_transfer`), reference, reason, created_by, processed_at |
| `payment_webhook_events` | event_id UQ (idempotency), event_type, payload JSON, processed_at, result |
| `coupon_usage.order_id` | FK `fk_coupon_usage_order` added in 0008 |
| `orders` (+ Phase 9) | delivery_method_id (FK SET NULL), delivery_method_name, delivery_days JSON `{min,max}` — snapshot of the chosen delivery option |
| `refunds` (+ Phase 9) | return_id (FK `fk_refunds_return`, SET NULL) |
| `invoices` | number UQ (`INV/2026-27/00001`, `CN/2026-27/00001`), doc_type (`invoice/credit_note`, CHECK), financial_year, order_id, user_id, original_invoice_id (credit note → invoice), return_id, issued_at, reason, **seller JSON, buyer JSON** (incl. GSTINs, printed terms/footer), place_of_supply, is_interstate, **lines JSON** (item lines with order_item_id, HSN, qty, MRP, rate, discount, taxable, rate %, CGST/SGST/IGST, total; plus a `shipping` line), taxable_value, cgst, sgst, igst, total_gst, round_off, total_amount. The PDF is always drawn from this row |
| `returns` | number UQ (`RET/…`), order_id, user_id, status (`requested/approved/rejected/received/refunded/cancelled`), reason, comments, refund_amount, includes_shipping, staff_note, reject_reason, requested/approved/received/refunded/closed_at, handled_by, refund_id (FK `fk_returns_refund`) |
| `return_items` | return_id, order_item_id, quantity (CHECK > 0, UQ return+item), refund_amount, condition (`resaleable/damaged`), restocked |

**Order flow.**
`pending` (online, awaiting payment; stock *reserved*) → `confirmed` (payment verified, reservation becomes a sale; COD orders start here with stock deducted) → `processing` → `packed` → `shipped` → `out_for_delivery` → `delivered` (pickup: `packed` → `delivered`). `cancelled` from pending/confirmed (customer) or up to packed (staff): stock restored or reservation released, voucher use released, online payments refunded through the gateway. `refunded` when a delivered order is fully refunded outside a return; `returned` when every item came back through returns. Home-delivery orders are shipped only with a delivery partner and tracking number (`shipping_service.ship`, packed → shipped); later delivery updates move the order (out for delivery, delivered, returned to sender → cancelled with restock, refund and credit note). Pickup orders go packed → delivered ("collected").

**Placing an order** (`order_service.place_order`, one transaction): lock the cart → lock the stock rows (sorted ids) → re-price with the engine → refuse if anything can't be sold, the voucher no longer applies, or the total differs from `expected_total` (409 `price_changed`, nothing written) → snapshot → reserve (online) or deduct (COD) → redeem the voucher → empty the cart → audit → commit.

**Payments.** `POST /orders/{id}/pay` creates a Razorpay order for the exact amount (paise) and a `payments` row; checkout.js returns `{order_id, payment_id, signature}`; `POST /payments/verify` checks `HMAC_SHA256(order_id|payment_id, key_secret)`, then **fetches the payment from Razorpay** and requires it to be captured (authorised ones are captured), for the same gateway order and amount. Webhooks (`X-Razorpay-Signature` = HMAC of the raw body with the webhook secret) are stored once per event id and go through the same `_mark_captured`, which locks the payment row and is idempotent. A payment that arrives after the order was cancelled (e.g. window expired) marks it `needs_attention` for a refund. Unpaid orders past `payment_due_by` are cancelled lazily and by `python -m app.jobs.expire_orders`. `PAYMENT_GATEWAY=fake` swaps in a signed test gateway for development; its checkout endpoint returns 404 with Razorpay.

### 4.6 Storefront (Phase 7)
| Table | Key columns | Notes |
|---|---|---|
| `products` (+) | rating_avg DECIMAL(3,2), rating_count | kept in sync by `review_service.refresh_rating()` on every approve / reject / edit / delete |
| `product_reviews` | id, product_id, user_id, rating 1–5, title, body, status (`pending/approved/rejected`), verified_purchase, moderated_by/at, reject_reason | UQ(user_id, product_id); CHECK(rating 1–5); IX(product_id, status, created_at) |
| `wishlists` | id, user_id, product_id, created_at | UQ(user_id, product_id); add is idempotent (INSERT IGNORE) |
| `recently_viewed` | user_id, product_id, viewed_at | PK(user_id, product_id); upsert on view, trimmed to the newest 30 per customer |
| `banners` | id, title, subtitle, image_url, link_url (site path or https:// only), cta_label, placement (`hero/strip`), theme, sort_order, is_active, starts_on, ends_on | live = active and within dates (IST) |
| `content_pages` | id, slug (about, contact, privacy, terms, returns), title, body (light Markdown, rendered without HTML), is_published, updated_by | starter text created by the seed when missing |

**Catalogue visibility rule:** a product is listed only when it is active, not deleted, its category (and subcategory) are active and at least one active variant has a current price. Listing, search, details, cards, wishlist and related products all use this one rule (`storefront_service._base`). Price filters and sorting use a SQL approximation of the price incl. GST; every amount shown is computed in Python with the pricing helpers.

### 4.7 Shipping (Phase 9) & engagement (Phase 10)
| Table | Key columns / notes |
|---|---|
| `shipping_methods` | code UQ, name, description, charge (GST-incl.), free_above (NULL = never free), days_min ≤ days_max (CHECK), cod_allowed, is_active, is_default (one), sort_order. Migration 0009 moved `shipping.flat_charge` / `free_above` settings into a "Standard delivery" row |
| `serviceable_pincodes` | pincode UQ, city, state_code, cod_available, extra_days, is_active — consulted only when `shipping.restrict_to_pincodes` is on (COD and extra days apply to listed codes) |
| `delivery_partners` | name UQ, contact_phone/email, tracking_url template with `{tracking}`, notes, is_active |
| `shipments` | order_id **UQ** (one per home-delivery order), partner_id (RESTRICT), partner_name snapshot, tracking_number, tracking_url, status, shipped_at, expected_by, delivered_at, created_by |
| `shipment_events` | shipment_id, status, location, note, happened_at, created_by |
| `notification_templates` | (event, channel) UQ — channel in_app / email / sms; subject, body with `{placeholders}` (only those listed for the event are accepted), is_active (off = that channel is off for the event), provider_template_id (DLT template id for MSG91), updated_by. Synced from `app/notifications/defaults.py` on seed (new events added, staff edits kept) |
| `notifications` | in-app inbox: user_id, event, title, body, link (site path), campaign_id, read_at, created_at |
| `notification_outbox` | email/SMS queue and delivery log: channel, event, user_id, campaign_id, recipient, subject, body, html, provider_template_id, variables (JSON, for template-based SMS), status queued/sent/failed/skipped, attempts, next_attempt_at, last_error, provider, provider_ref, sent_at |
| `campaigns` | promotional offers: title, body, link, audience (all / members / non_members / plan) + plan_id, channels JSON, counts JSON, sent_at, created_by |
| `users` (+) | `marketing_email`, `marketing_sms` — consent for promotional messages (transactional messages are always sent) |
| `customer_memberships` (+) | `expiry_reminded_at`, `expired_notified_at` — reminders go once per membership |

**Notifications** (`notification_service`). Business code calls `notify(db, event, user, ctx, link)` inside its own transaction: it writes the in-app row and one outbox row per enabled channel (store switch in Settings → Notifications × template on/off × the customer has an email/phone). If the business transaction rolls back, nothing is sent. `dispatch()` (job `python -m app.jobs.notifications`, every minute; also "Send queued now" in admin) claims due rows with `SELECT … FOR UPDATE SKIP LOCKED`, so several workers are safe; temporary errors retry after 1, 5, 15, 60, 180 min up to `NOTIFY_MAX_ATTEMPTS`, permanent errors (bad address, rejected number) fail at once. Providers live in `app/notifications/providers.py` (console, SMTP, Twilio, MSG91 flow API with the DLT template id + variables, memory for tests), chosen by `EMAIL_BACKEND` / `SMS_BACKEND`. Emails are plain text + escaped HTML; promotional emails carry an opt-out note. Membership reminders are sent by the same job `expiry_reminder_days` before the end and once after expiry.

**Reports** (`report_service`, exports in `report_export`). Every report returns one structure — `{key, title, date_from, date_to, summary[], chart[], sections: [{title, columns: [{key,label,type}], rows, totals, note}], notes[]}` — which the screen renders and the exporters turn into PDF (ReportLab), Excel (openpyxl, numeric cells with formats) or CSV (UTF-8 with BOM). Conventions: periods are IST calendar days (inclusive); sales = orders not pending/cancelled, by `placed_at`; refunds counted when issued; GST report from invoices minus credit notes (by `issued_at`), plus membership fee GST and input GST from confirmed goods receipts less purchase returns; COGS = `order_items.unit_purchase_cost` (weighted average cost at sale) less cost of returned items; sales with no recorded cost are flagged. Purchase values, costs and profit require `reports.profit`; the dashboard filters tiles by the viewer's permissions.

**Invoices and credit notes** (`invoice_service`, PDF in `invoice_pdf`, ReportLab + bundled DejaVu fonts for ₹). The invoice is built from the order's own frozen figures and must reproduce `grand_total` exactly. Credit notes take shares of each invoice line by cumulative rounding (`round(v·(before+now)/qty) − round(v·before/qty)`), so all credit notes for an order sum to the invoice to the paisa; the remaining round-off goes on the credit note that completes the order. **Returns** use the same function, so the refund always equals the credit note.

### 4.8 Transactions & integrity
- Checkout, payment capture, cancellation, return approval, purchase receipt and stock adjustment each run inside **one DB transaction** with `SELECT … FOR UPDATE` on the affected `product_stock` rows (sorted by id to avoid deadlocks).
- Coupon usage limits are checked and incremented in that same transaction (`UPDATE coupons SET used_count = used_count + 1 WHERE id = ? AND (usage_limit_total IS NULL OR used_count < usage_limit_total)`).
- Orders and invoices are written from the computed snapshot; later price/plan edits never touch them.

---

## 5. Price calculation engine (implemented in Phase 6: `app/pricing/engine.py`)

Inputs per line: `mrp`, `sale_value`, `gst_rate`, `price_includes_gst`, `quantity`, customer's active membership (resolved rule), cart-level coupon, place of supply, settings.

```
for each line:
  1. base        = sale_value × qty                (MRP kept separately, never modified)
  2. member_disc = resolve(variant rule → category rule → plan default)
                   percentage: base × v/100 ; fixed: v × qty ; capped at base
  3. after_member = base − member_disc
coupon (cart level):
  4. validate (active, dates, min purchase on after_member subtotal, limits, first-order, members-only, eligible products/categories/plans)
  5. if membership applied and coupon/settings do not allow stacking → apply whichever gives the customer the larger total discount
  6. coupon_disc computed on eligible lines, capped by max_discount, distributed pro-rata across eligible lines (last line absorbs rounding)
  7. total_disc_line ≤ base  (stacking cap: discounts never exceed sale value)
per line GST:
  exclusive:  taxable = base − discounts ; gst = taxable × rate/100 ; line_total = taxable + gst
  inclusive:  gross = base − discounts ; taxable = gross × 100/(100+rate) ; gst = gross − taxable ; line_total = gross
  split:      intra-state → cgst = round(gst/2), sgst = gst − cgst ; inter-state → igst = gst
  MRP guard:  line_total / qty must be ≤ mrp  → else raise PriceAboveMRPError
shipping: from shipping method + free-shipping rules/coupon; taxed per settings
grand_total = Σ line_total + shipping + shipping_tax (+ optional round-off)
```
The engine returns a full breakdown object (per line and totals) which the cart, checkout, order snapshot, invoice and reports all reuse. It is versioned (`engine_version`) and stored on each order.

**As built (Phase 6)**
- The engine is a pure function: `calculate(lines, membership=, voucher=, policy=)`. `pricing_service.quote()` loads current prices, the customer's membership rules, the voucher and the store settings, then calls it. Nothing is written.
- Voucher checks are split: the service checks *who and when* (exists, active, dates, limits, first order, members/plans), the engine checks *value* (eligible items, minimum purchase measured on the payable amount after membership incl. GST, the discount maths).
- Membership discount is per unit (so the displayed member price × quantity matches), then the plan's per-order cap is split pro-rata. Voucher discounts are split pro-rata over eligible lines. All splits use largest-remainder allocation in paisa: parts always sum exactly and never exceed a line's value.
- Stacking: if the member discount is 0, or both the store setting and the voucher allow combining, the voucher applies to the value after membership. Otherwise `non_stack_strategy` decides: `best_for_customer` (compare both totals, membership wins ties), `voucher_replaces`, or `reject_voucher`.
- Delivery charge comes from the chosen delivery method (GST-inclusive charge, free from its threshold; Phase 9 — originally the `shipping.flat_charge` / `free_above` settings); its GST is extracted at the highest item rate (default), a fixed rate, or not at all. Store pickup charges nothing.
- The result carries `payable` (false when a line exceeds MRP and the ceiling is enforced) and, from the service, `issues`, `out_of_stock`, `place_of_supply` and `can_checkout`.

---

## 6. API map (all under `/api/v1`, documented at `/docs`)

| Prefix | Phase | Access |
|---|---|---|
| `/health` | 1 | public |
| `/auth` register · login · refresh · logout · logout-all · me · change-password | 1 | public / authenticated |
| `/account/addresses` CRUD + set-default | 1 | customer (own rows only) |
| `/admin/roles` (list, create, rename, delete, `/{id}/permissions`), `/admin/permissions` | 1 (custom roles: Nov 2026) | `roles.manage` (super admin) |
| `/admin/roles/options` (staff roles for the Staff screen) | Nov 2026 | `admins.manage` or `roles.manage` |
| `/admin/staff` (CRUD, reset password), `/admin/customers` (list, detail, status), `/admin/settings` (+ logo upload), `/admin/audit-logs` | 2 | `admins.manage`, `customers.manage`, `settings.manage`, `audit.view` |
| `/admin/categories`, `/admin/brands`, `/admin/products`, `/admin/products/{id}/images`, `/admin/products/{id}/variants` | 3 | `products.manage` (`products.view_cost` for purchase cost) |
| `/admin/suppliers`, `/admin/purchase-orders`, `/admin/inventory` | 4 | `purchases.manage`, `inventory.manage` |
| `/admin/memberships/plans` (CRUD, `/{id}/category-rules`, `/{id}/product-rules`), `/admin/memberships/members` (list, detail, `/activate`, `/cancel`, `/grant`), `/admin/memberships/product-prices/{product_id}` | 5 | `memberships.manage` (product prices: `products.manage`) |
| `/memberships/plans` (with the caller's join/renew/upgrade quote), `/memberships/me`, `/memberships/purchase`, `/memberships/me/{id}/cancel`, `/memberships/popup` | 5 | public plans; rest customer |
| `/admin/coupons` (list with status filter, CRUD, detail with usage), `/admin/pricing/quote` (staff calculator: any customer, any delivery state) | 6 | `coupons.manage`; calculator: `products.manage` or `coupons.manage` |
| `/pricing/quote` (works signed out), `/coupons/mine` | 6 | public (rate-limited) / customer |
| `/store/home`, `/store/categories`, `/store/products` (search, filters, facets, sort), `/store/search/suggest`, `/store/products/{slug}` (+ `/reviews`), `/store/cards`, `/store/compare`, `/store/pages/{slug}` | 7 | public (listing and suggestions rate-limited); writing reviews: customer |
| `/account/wishlist`, `/account/recently-viewed` | 7 | customer |
| `/admin/banners` (+ image), `/admin/pages`, `/admin/reviews` (+ moderate), `/admin/brands/options` | 7 | `content.manage`; brand options: catalogue staff |
| `/cart` (get, items, merge, coupon), `/cart/guest` (price a browser cart), `/checkout/options`, `/orders` (place, list, stats, detail, cancel, pay), `/payments` (history), `/payments/verify`, `/payments/failed`, `/payments/membership/{id}`, `/payments/fake-checkout` (test gateway only) | 8 | customer (guest cart: public, rate-limited) |
| `/payments/webhook/razorpay` | 8 | Razorpay (signature required) |
| `/admin/orders` (list + filters, summary, detail, status, cancel, refund, clear-attention), `/admin/payments` | 8 | `orders.manage`; refunds and payments: `payments.manage`; cost/profit: `products.view_cost` |
| `/store/delivery` (methods, pickup, return window), `/store/delivery/check?pincode=` | 9 | public (check rate-limited) |
| `/account/invoices` (+ `/{id}/pdf`), `/orders/{id}/returnable`, `/orders/{id}/returns`, `/account/returns` (+ detail, cancel) | 9 | customer (own rows only) |
| `/admin/orders/{id}/ship`, `/admin/orders/{id}/shipment-events`, `/admin/shipping/shipments`, `/admin/shipping/partners` (list) | 9 | `orders.manage` or `shipping.manage` |
| `/admin/orders/{id}/invoice`; `/admin/invoices` (list + totals, detail, PDF) | 9 | `orders.manage`; register also `reports.view` |
| `/admin/returns` (list, detail, approve, reject, receive, refund) | 9 | `returns.manage` |
| `/admin/shipping/methods`, `/pincodes`, `/partners` (write), `/report` | 9 | `shipping.manage` |
| `/admin/dashboard` (tiles + charts, filtered by permission) | 10 | any staff |
| `/admin/reports` (catalogue), `/admin/reports/{key}?date_from&date_to&group`, `/admin/reports/{key}/export?format=pdf|xlsx|csv` — keys: sales, products, categories, customers, memberships, vouchers, gst, inventory, purchases*, pnl* | 10 | `reports.view`; * and cost/profit columns: `reports.profit` |
| `/account/notifications` (list, `?unread`, unread-count, `/{id}/read`, read-all), `/account/preferences` (offer consent) | 10 | customer (own rows only) |
| `/admin/notifications/templates` (list, edit, `/{id}/test`), `/outbox` (delivery log, `/{id}/retry`), `/dispatch`, `/campaigns` (list, send, `/audience` preview) | 10 | `notifications.manage` |

### 6.1 Membership lifecycle (Phase 5)
- **Request:** a customer asks to join / renew / upgrade; the server quotes the price (upgrade credit = amount paid × unused share of the current period, rounded half-up) and creates a `pending` membership. One open request per customer.
- **Payment:** customers pay online (Phase 8, same verification as orders), or staff **record the payment received at the counter**; the amount must equal `amount_due` and non-cash methods need a reference. Free plans (₹0 due) activate immediately. The browser can never activate a membership.
- **Activation:** new/upgrade start now (the upgraded membership ends now and becomes `upgraded`); a renewal starts exactly when the current period ends. Expiry is applied lazily whenever memberships are read.
- **Cancellation:** staff cancel with an optional refund (suggested: prorated unused share; never more than paid); refunds are separate transactions, so plan revenue = payments − refunds.
- **Member price** (pure function `app/pricing/membership.py`): resolve the most specific rule, take the discount off the sale value (never below zero; a "member price" rule above sale value gives nothing), then GST is added (exclusive) or extracted (inclusive). MRP is never changed. Phase 6 plugs this into the cart pricing engine together with vouchers and the per-order cap.
- **Timestamps** are stored as naive UTC truncated to whole seconds (MySQL `DATETIME` rounds fractions, which could otherwise place "now" in the future).

---

## 7. Security model
- **Passwords:** bcrypt (cost 12), min 8 chars with letters + digits.
- **Tokens:** access JWT (15 min, HS256, claims `sub`, `role`, `tv`, `type`, `jti`); refresh JWT (7 days) stored **hashed** in `refresh_tokens`, delivered as an httpOnly, SameSite=Lax cookie scoped to `/api/v1/auth`. Rotation on every refresh; reuse of an already-rotated token revokes the whole token family (theft detection). Password change / logout-all bumps `users.token_version`, invalidating every outstanding access token.
- **Roles:** three built-in roles (Super Admin, Admin, Customer) plus any number of **custom staff roles** made by the Super Admin (`POST/PATCH/DELETE /admin/roles`; role codes are generated from the name). Every role except Customer is a staff role (`permissions.is_staff`). Super Admin and Customer can't be changed. A role in use (including by removed staff accounts) can't be deleted.
- **Authorization:** `require_permissions("x.y")` dependency on every admin route; super admin implicitly holds every permission; customer endpoints always filter by `current_user.id` and return 404 (not 403) for other users' rows to avoid leaking existence.
- **Errors:** every error is JSON `{detail, code, errors[]}`; unexpected exceptions are logged server-side and returned as a generic `internal_error` 500 (no internals). Report exports prefix text starting with `= + - @` with an apostrophe (spreadsheet formula injection). Email headers with line breaks are refused (header injection).
- **Session restore:** the refresh token stays in an httpOnly cookie; the browser only keeps a non-secret `has-session` marker so guests skip the refresh call. Store pages wait for the session to be restored before loading prices (members always see their own price).
- **Other:** Pydantic validation on all input, ORM queries (the only hand-written SQL is three fixed statements in the GST report, literal text with bound parameters), per-IP rate limits on auth endpoints, strict CORS allow-list, upload MIME/extension/size checks with random filenames outside the code tree, Razorpay HMAC signature + webhook secret verification (payments confirmed only after fetching them from Razorpay; the API refuses to start in production with the test gateway or without Razorpay secrets), audit log on security and financial events, secrets from environment only.

- **Phase 12 hardening:**
  - **Production start-up guard.** With `ENVIRONMENT=production` the API refuses to start, listing every problem, if it finds:
    - a weak or sample JWT secret;
    - a gateway other than Razorpay, or missing Razorpay keys;
    - non-secure cookies;
    - http or localhost CORS origins;
    - a non-https site URL;
    - the sample database password;
    - on a fresh database, the sample super-admin password.
  - **Per-account lockout.** After `LOGIN_MAX_FAILURES` wrong passwords in `LOGIN_LOCK_MINUTES` the account is locked. Failures are counted from the audit log since the last successful sign-in.
  - **Rate limits.** Answers are JSON 429 with `Retry-After`. Clients cannot fake their IP: nginx overwrites `X-Forwarded-For`, and uvicorn trusts it only from nginx.
  - **Response headers.** HSTS in production; `Permissions-Policy`; `Cache-Control: no-store` on the API; uploads are immutable-cached under `default-src 'none'`.
  - **Next.js.** CSP, `X-Frame-Options: DENY`, `nosniff`, a Referrer-Policy and no `X-Powered-By`.
  - **Compression.** JSON is gzipped except `/auth` responses, which carry tokens (BREACH).
  - **Uploads.** Only the PNG, JPEG and WebP decoders ever run on an upload.
  - **Swagger.** `DOCS_ENABLED` turns it off in production.
  - **Dependencies.** Pinned in `requirements.lock`, with `pip-audit`, `npm audit` and `bandit` all clean.

---

## 8. Testing (Phase 11)
- Backend: pytest + HTTPX TestClient against a real MySQL test database rebuilt from migrations each run; `pytest-cov` for lines; a route recorder (`ROUTE_COVERAGE`) proves every API route is called; the security sweep enumerates routes from the OpenAPI schema, so new endpoints are covered automatically.
- Frontend: Playwright against the real API and a production build — module specs, the spec's 16-step journey, a crawl of every page on desktop and phone, and error/loading/session state tests.

- Performance (Phase 12): `test_query_counts.py` runs 27 endpoints at a small size and at three times the data. The query count may not grow, and no endpoint may exceed 40 queries, so any N+1 query fails the build. `scripts/perf_seed.py` and `scripts/bench.py` measure timings on a year of data (21,900 orders).
- Deployment (Phase 12): `frontend/scripts/prod-smoke.mjs` checks a deployed site through nginx and TLS in a real browser (see DEPLOYMENT.md).

## 9. Performance notes (Phase 12)
- **Reports aggregate in MySQL.** Product and category sales use one GROUP BY with a refunded-returns subquery. GST sums the frozen invoice lines with `JSON_TABLE`. These replaced Python loops over every order line, making yearly reports 5–10× faster.
- **Covering indexes (migration 0011)** for the order date, the sales totals, order-item money, invoice totals and the date columns used by reports.
- **List counts** for invoices and payments join other tables only when there is a search term.
- **Eager loading.** Cart and pricing load a variant's product and images up front. The order → customer relationship uses `selectin`, so lists stay on the date index.

## 10. Deployment (Phase 12)
- Docker Compose runs five services: `db` (MySQL 8.4), `api` (uvicorn, 2 processes, runs migrations and the idempotent seed before serving), `worker` (`python -m app.jobs.worker`), `web` (`next start`) and `nginx`. Only nginx is published.
- Uploads and the database are kept in named volumes.
- `deploy/scripts/backup.sh` takes a consistent `mysqldump` plus an uploads archive with checksums and prunes old backups. `restore.sh` checks the checksums and asks for confirmation.
- Full procedure, including TLS, updates, operations and dependency updates: `docs/DEPLOYMENT.md`.

## 11. Development phases & gates
Each phase ends with: migration applied on a clean DB → automated tests executed and passing → test report updated → checklist ticked. The next phase starts only after that gate. See `PROGRESS.md`.
