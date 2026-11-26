# Test Report — Phases 1–12 (final)

**Last run:** 20 Nov 2026 · **Environment:** Ubuntu 24.04, Python 3.13, MySQL 8.0.46, Node 22, Next.js 16.4, Chrome (Playwright 1.65), nginx 1.24 (production rehearsal)

Every result below comes from actually running the suites in this repository. Nothing is marked as passed unless it ran and passed. Each phase re-runs **all** earlier tests (regression).

## Summary

| Suite | Tool | Tests | Passed | Failed |
|---|---|---|---|---|
| Backend API, security, DB integrity, GST & pricing engine | Pytest + HTTPX (FastAPI TestClient) against real MySQL 8 | 674 (66 P1 + 66 P2 + 84 P3 + 39 P4 + 34 P5 + 48 P6 + 17 P7 + 26 P8 + 15 P9 + 21 P10 + 238 P11 + 20 P12; 197 of these are the generated per-route guest checks) | 674 | 0 |
| Frontend end-to-end | Playwright on Chrome, real API + fresh production build | 47 (7 P1 + 4 P2 + 3 P3 + 2 P4 + 1 P5 + 2 P6 + 3 P7 + 3 P8 + 3 P9 + 3 P10 + 15 P11 + 1 P12) | 47 | 0 |
| Frontend static checks | ESLint (Next.js + React Compiler rules) | — | clean | 0 |
| Frontend production build | `next build` | 70 pages | built | 0 |
| Migrations | `alembic upgrade → downgrade base → upgrade` on every test run; `alembic check` (models ↔ migrations) | 11 revisions | ✅ | 0 |
| Post-deploy smoke test (Phase 12) | `frontend/scripts/prod-smoke.mjs`, Chrome through nginx + TLS, `ENVIRONMENT=production` | 32 with `--write` + 20 read-only (before and after a restore) | all | 0 |
| Security tooling (Phase 12) | `pip-audit` (lock file) · `npm audit` · `bandit -ll` | — | clean | 0 |

The E2E suite was run twice in a row against the same database to confirm it is repeatable. **After Phase 12, the final two full runs on the final code were 47/47 both times** (0 failures, 0 flaky, 0 skipped per the JUnit output). The backend suite was then run once more on the final code: 674/674. One label was corrected afterwards (defect 14), and the 15 E2E tests covering order pages were re-run: 15/15. After Phase 11 the final two full runs on the final code were 46/46 both times; the backend suite was re-run on the same code (654/654). Earlier Phase 11 runs found the issues below; after each fix the suites were run again. After Phase 10 the final two full runs, on the final code, were 31/31 both times (70 pages built); the backend suite was re-run on the same code (416/416). Earlier Phase 10 runs found the issues below; after each fix both suites were run again. After Phase 9 three full runs were 28/28 (67 pages built each run): two in a row, then one more on the final code after changing the dashboard's phase counter. After Phase 8 the last three full runs were 25/25 each (two in a row, then one more after two final layout fixes found in screenshot review). After Phase 7 the final two full runs on the final code were 22/22 both times (52 pages built each run). Earlier Phase 7 runs found the issues listed below; each was fixed and the full suite re-run. (Phase 6: 19/19 twice; Phase 5: 17/17 twice.)

## Defects found by testing and fixed

### Phase 12
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | `pip-audit` against the exact lock file | **Pillow 12.3.0 had about 20 published advisories** in its image decoders (TIFF, BMP, GIF and others). A run against open version ranges had wrongly said "no known vulnerabilities" | Pillow ≥ 13.0. Uploads now open with only the PNG, JPEG and WebP decoders, so the others never touch an upload (tested by making the TIFF decoder explode) |
| 2 | `pip-audit` | **opentelemetry-api 1.45.0** (pulled in by FastAPI) had 2 CVEs | Floor of 1.45.2 in `requirements.txt` |
| 3 | Production rehearsal | **`httpx` was missing from the runtime requirements.** It was listed only for tests, but the SMS providers import it, so a production image would have crashed on its first start (during the seed) | Added to `requirements.txt`. The rehearsal imports every module of the app from a venv built only from `requirements.lock` |
| 4 | Production rehearsal | **Checkout stranded the customer when the payment gateway was unreachable.** The order was saved and the cart emptied, but the customer stayed on an empty checkout page with only an error | Customers are taken to the saved order with "We couldn't start the payment… pay within N minutes", and "Pay now" retries from there (new E2E test) |
| 5 | Hardening test | **`CORS_ORIGINS=https://a,https://b` (the documented comma format) crashed the API at start-up** | Accepts a comma-separated list or a JSON list |
| 6 | Query-count test | **N+1 queries in the cart:** each line loaded its product and images separately, so a cart made 42 queries | Eager loading: 22 queries, whatever the cart size |
| 7 | Benchmark on a year of data | **Yearly product, category and GST reports and the Excel export took 1.6–5.4 s**, because every order line was summed in Python | Aggregated in MySQL, plus covering indexes (migration 0011): 0.3–0.85 s |
| 8 | Benchmark | Order, invoice and payment lists counted rows through joins they didn't need; the order list ignored the date index | Plain counts unless searching; `selectin` loading of the customer: 188 → 24 ms |
| 9 | Security review | **No per-account lockout:** the per-IP limit could be avoided by spreading guesses over many addresses | Locks after `LOGIN_MAX_FAILURES` (10) failures in `LOGIN_LOCK_MINUTES` (15). A successful sign-in resets the count |
| 10 | Security review | Missing **HSTS**, Permissions-Policy and `no-store` on API answers; no CSP on the web pages; Next.js announced itself (`X-Powered-By`) | Added (API and `next.config.mjs`); checked through nginx in the rehearsal |
| 11 | Security review | The API would start in production with **non-secure cookies, http/localhost CORS origins, an http site URL or the sample DB password**, and the first super admin could be created with the sample password | Start-up refuses and lists every problem |
| 12 | Security review | Rate-limited answers did not use the app's error format (`{detail, code}`) and had no `Retry-After` | JSON `{"code": "rate_limited"}` plus `Retry-After: 60` |
| 13 | `bandit` | The new GST SQL built its statements with f-strings. Only constants were interpolated, but a reviewer couldn't tell that at a glance | Literal SQL with bound parameters: bandit reports nothing at medium or high severity |
| 14 | Screenshot review | The order page's Payment card said **"Paid online" on an unpaid order** (the label meant "payment method") | "Online payment". The 15 E2E tests that cover order pages (checkout, crawl, mobile, fulfilment) were re-run on that change: 15/15 |

### Phase 11
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | Journey test | **Members saw guest prices** ("Gold members pay …") on store pages after a reload or an opened link: pages loaded products before the browser had restored the sign-in, and never reloaded | Store pages wait for the session and reload when the viewer changes (`useViewer`); the journey test checks "Your … price" after a fresh load |
| 2 | Journey test | The membership popup ("once per sign-in") **never reappeared after signing out and in again** in the same tab | Sign-out forgets the per-sign-in flags |
| 3 | Page crawl | The **category bar pushed every store page sideways** when names were long (the Membership link went off-screen) | Names shrink with an ellipsis (full name on hover); Membership never shrinks |
| 4 | Page crawl (phone) | Six admin pages (product, PO, supplier, customer, offers, delivery log) were **wider than a phone** — grid columns grew to fit wide tables | Grid children may shrink (`min-width: 0`), tables scroll inside their box, page-header buttons wrap, long names/emails wrap; every two-column layout uses `minmax(0,1fr)` |
| 5 | Security test | Customer names like `=HYPERLINK(…)` went **unescaped into CSV/Excel exports** (formula injection) | Text starting with `= + - @` is prefixed with an apostrophe in CSV and Excel |
| 6 | Security test | Unexpected server errors returned plain-text "Internal Server Error" | JSON `{"detail": "Something went wrong…", "code": "internal_error"}`; details only in the server log |
| 7 | SMTP test | A line break in an email subject (header injection) **crashed the email provider** | Refused as a permanent delivery failure; never sent |
| 8 | Page crawl | Guests' browsers made a sign-in check on every page and logged a 401 error | A non-secret "signed in on this browser" marker; without it the check is skipped |
| 9 | Page crawl | The home page had **no main heading** when banners were shown (screen readers, search engines) | Hidden page heading with the store headline |
| 10 | States test | Unknown addresses showed the framework's bare 404 | Branded "We couldn't find that page" with links to the shop and home |
| 11 | Full E2E run | The journey test left its membership plan active (it read the plan id wrongly), so its popup covered later tests | Id read reliably; clean-up now fails loudly instead of silently |
| 12 | Full E2E run (1 of 4) | A Phase 7 test matched the result count of the hidden previous page | Test looks at visible elements only |

### Phase 10
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | Pytest | The delivery job read the database through an old snapshot, so messages queued by other requests weren't seen until later | The job starts each run with a fresh transaction |
| 2 | Playwright | Downloaded exports (and invoice PDFs) were saved as `products-report.csv` instead of the server's name with the dates: the browser can't read `Content-Disposition` across origins unless the API exposes it | CORS now exposes `Content-Disposition`; covered by a backend test and the E2E export checks |
| 3 | Screenshot review | Offer audience preview said "1 opted in" when 6 customers had agreed: the database `SUM` of a yes/no column came back as yes/no (6 → yes → 1). Sending was not affected | Counted with `CASE`; test now has several opted-in customers |
| 4 | Screenshot review | P&L showed a 93 % margin: demo stock was added without a purchase cost, so those sales counted as free | P&L and product reports flag sales with no recorded cost; demo catalogue now seeds realistic costs; new test |
| 5 | Playwright | The new dashboard tiles ("Customers", "Products") are links too, so older tests that clicked "Customers" found two links | Tests use the exact sidebar link name; app behaviour correct |
| 6 | Playwright (1 failure in a full run) | Phase 9 test matched "Return … requested" in both the toast and the order's history | Test looks in the toast only |
| 7 | Playwright | The sign-up "Send me offers … by email" label also matched the "Email" field | Label reworded |
| 8 | Playwright (1 failure in a full run) | "Top products" ranking on the shared E2E database depended on orders left by earlier runs (ties) | Test checks the list instead of a rank; ties now sort by name |
| 9 | Screenshot review | "1 orders" on the dashboard; "Quantity 0" on delivery rows of the HSN summary | Fixed wording; delivery rows leave quantity blank |

### Phase 9
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | `alembic check` | Returns and refunds point at each other; the circular foreign key was silently left out of the new tables | Created explicitly after both tables exist; downgrade drops it first; round-trip and `alembic check` clean |
| 2 | Phase 8 regression tests | Staff could mark a home-delivery order "shipped" without a delivery partner or tracking number | Shipping now requires partner + tracking number; delivery updates move the order; old tests updated to the new flow |
| 3 | Playwright | Two form fields matched the label "Update" | Exact label match in the test |
| 4 | Review while writing tests | Delivery charges were two global settings, so there could only ever be one delivery option | Moved into delivery methods (migration keeps the store's current charge and threshold as "Standard delivery") |
| 5 | Review | Test-generated delivery methods and partners would pile up and appear at checkout in later E2E runs | E2E setup switches off methods/partners named `E2E…` |
| 6 | Review | The admin dashboard's phase tracker still said 8 of 12 | Shows 9 of 12 |

### Phase 8
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | Review while writing tests | Test-gateway payment ids were longer than the 64-character payment-id column | Shorter id format (≤ 58 chars); Razorpay's own ids are well within the limit |
| 2 | Review while writing tests | The order's pricing snapshot could contain values that can't be stored as JSON | Snapshots are JSON-encoded before saving |
| 3 | Playwright | The Phase 7 test expected "Add to cart" to be disabled; it is now live | Out-of-stock options show "out of stock" instead of the buttons; test updated |
| 4 | Playwright (1 failure in a full run, traced) | The membership promo popup loads a moment after sign-up and opened on top of a later click (the click closed the popup instead) | Tests wait for the popup and close it; app behaviour was correct |
| 5 | Playwright (1 failure in a full run) | A product card's "Add" was clicked before the search page was interactive | The test retries until the card turns into a quantity stepper |
| 6 | Playwright | Next.js keeps the previous page mounted but hidden, so cart and checkout totals matched twice | Tests only look at visible elements |
| 7 | Screenshot review | Admin order page scrolled sideways: a long gateway payment id couldn't wrap | Payment ids wrap; columns can shrink (`min-w-0`) |
| 8 | Lint (React Compiler rules) | Cart and checkout set state directly inside effects | Derived state and `useApiQuery` instead |
| 9 | Review | The admin dashboard's phase tracker still said 6 of 12 | Shows 8 of 12 |
| 10 | Security review | **The test payment gateway could have been left on in production**, where a customer could produce their own "payment" | The API refuses to start with `ENVIRONMENT=production` unless `PAYMENT_GATEWAY=razorpay` and all three Razorpay secrets are set (tested) |

### Phase 7
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | Playwright (full suite) | **Brand dropdowns loaded only the first 100 brands** (Phase 3 code): with more brands, newer ones couldn't be chosen on a product | New unpaginated `GET /admin/brands/options`; dropdowns use it; regression test with 105 brands |
| 2 | Playwright | **Banner image upload failed**: sent without the multipart content type | Same upload headers as the other image uploads |
| 3 | Playwright (mobile) | **Duplicate element ids**: the filter panel is rendered twice (sidebar + phone dialog) with the same ids, so the dialog's labels pointed at the hidden copy (wrong field for screen readers) | Ids generated per panel (`useId`) |
| 4 | Playwright | Filter checkboxes only changed once the URL had updated, so they didn't react to the click itself | Checkboxes react immediately and are reset from the URL with each result |
| 5 | Screenshot review | Mobile header pushed "Sign in" off-screen; "In stock" wrapped on cards; empty "Get in touch" heading without contact details; hero arrow overlapped the headline | Compact logo and hidden compare icon on phones; no-wrap stock label and icon-only compare; footer section shown only with details; wider hero padding |
| 6 | Backend test | Discount badge used a field that doesn't exist on the price breakdown | Uses `saving_vs_mrp_pct`, rounded **down** so a badge never overstates the saving |
| 7 | Playwright (test code) | A Phase 1 test opened `/register` before sign-out had finished; the still-valid session sent it back to the account page (1 failure in 2 runs) | The test waits for sign-out to complete; same fix for a second sign-out in that spec |
| 8 | Test code | "Title" also matched "Subtitle" in the banner dialog | Exact label match |

### Phase 6
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | Backend test | A plan-restricted voucher told non-members "members only" instead of which plans qualify | The plan check runs first, so the message names the plans |
| 2 | Review while writing tests | Staff who manage memberships (Phase 5) or vouchers couldn't use the product picker, which only allowed inventory, purchasing and product staff | The picker search also allows `memberships.manage` and `coupons.manage`; it now also returns the product id |
| 3 | Playwright, 1 failure in 4 full runs | A click hung for the whole 2-minute test timeout with no clue where. Cause: Next.js keeps the previous page mounted but hidden, and "Add product" also matched the hidden voucher form's "Add product to voucher" box | Exact selector; Playwright now has a 15 s action timeout so any hang names the step |
| 4 | Playwright, after adding that timeout | **Success toasts sat on top of the product form's "Create product" button** (top-right, expanded and paused while the pointer was over them). Users had to wait for them to clear | Toasts moved to top-centre, clear of header actions and the sticky side columns |
| 5 | Screenshot review | The price calculator squeezed the item table next to the basket, cutting off the GST and Total columns at laptop widths | The result goes below the basket until very wide screens; the item column no longer wraps word by word |

### Phase 5
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | Backend test | Creating a plan with eligibility rules failed: a Decimal (minimum spend) can't be stored in a JSON column | Eligibility is converted to JSON-safe values before saving |
| 2 | Backend test | A just-activated membership briefly looked like it "starts later": MySQL DATETIME **rounds** fractional seconds, so a timestamp could be stored up to 0.5 s in the future | All server timestamps are truncated to whole seconds (`utcnow()`), app-wide |
| 3 | Backend test | Complimentary grants failed: "complimentary" didn't fit the `kind` column (12 chars) | Column widened to 20 (migration 0005) |
| 4 | Backend test | Free/complimentary amounts showed "0" instead of "0.00" | Zero amounts use a 2-decimal constant |
| 5 | Screenshot review | The product's member-prices card listed inactive plans, cluttering it | Shows active plans only (inactive on request: `include_inactive=true`) |
| 6 | Playwright (test code) | Expected the page to be clickable while the new "member" popup was open; the app was right (each popup mode is shown once) | Test now checks and dismisses the member popup |

### Phase 4
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | Concurrency test (12 parallel purchase orders) | **Deadlock when two documents took the first number of a new year/type at the same time**: both locked the missing sequence row's gap, then both inserted | The sequence row is created in its own short transaction (`INSERT IGNORE`) before being locked; 6/6 repeated runs clean |
| 2 | Test | Inter-state totals showed CGST/SGST as "0" instead of "0.00" | All document totals pass through the money formatter |
| 3 | Test | Stock summary query failed (duplicate column label) | Explicit column list for the summary |
| 4 | Test harness | Test session saw stale stock because MySQL REPEATABLE READ kept its old snapshot | Harness ends its transaction before re-reading (app sessions were unaffected) |
| 5 | Screenshot review | Out-of-stock rows showed "@ ₹0.00 avg", suggesting a zero cost | Value column shows "—" when nothing is on hand |
| 6 | Playwright (test code) | Ambiguous selectors ("Supplier", "Inventory", "Ordered", toast regexes) | Selectors scoped/anchored; app behaviour was correct |

### Phase 3
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | Playwright | **Submitting the "Add variant" dialog also re-saved the whole product form**: the dialog renders in a portal, but React bubbles its submit event to the surrounding product form | The dialog stops propagation and the product form ignores submits from any other form |
| 2 | Browser console during E2E debugging | **API returned 500 instead of 422** for non-numeric prices/quantities (e.g. "abc"): `decimal.InvalidOperation` escaped validation | One `_to_decimal` parser turns parse failures into field errors; 9 regression tests added |
| 3 | Playwright (intermittent) | After saving, the editor sometimes kept showing stale price history: timestamps are stored to the second, so `updated_at` didn't change when two saves fell in the same second | The editor refreshes on a per-save revision counter instead of the timestamp |
| 4 | Test run | Test cleanup tried to delete parent categories before subcategories (the RESTRICT foreign key correctly refused) | Harness deletes children first |
| 5 | Review | 12% and 28% GST no longer standard after GST 2.0 (22 Sep 2025) | Allowed GST rates are a setting (default 0, 0.25, 3, 5, 18, 40); 12/28 can be re-added |

### Phase 2
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | Playwright | **Edit staff dialog silently refused to save**: the dialog stayed mounted after "Add", so the hidden password field's *required* rule still blocked submission with no visible error | Dialog remounts per staff member/mode and hidden fields are unregistered (`shouldUnregister`) |
| 2 | `next build` | Dynamic route `/admin/customers/[id]` failed to prerender: Next 16 cache components require a Suspense boundary above anything reading the URL | Admin and customer areas now use a server layout with a Suspense boundary around the client shell |
| 3 | Playwright run | E2E runs silently used a stale build (an old server was reused, and a failed lint skipped the rebuild) | Playwright no longer reuses servers; `npm run test:e2e` always builds first; ESLint ignores Playwright output |
| 4 | Review | The audit log's expand-row workaround squeezed details into one column | DataTable gained proper full-width expandable rows (`isExpanded` / `renderExpanded`) |
| 5 | Review | Registration settings only took effect after a failed submit | The register page reads public settings: shows "Sign-ups are paused" and makes mobile mandatory when configured |

### Phase 1
| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | `alembic downgrade` | Migration not reversible on MySQL (index backing a foreign key dropped on its own, error 1091) | Downgrade drops tables child-first |
| 2–3 | ESLint | setState inside effects; `watch()` in validators | `useApiQuery` hook; RHF `(value, formValues)` validators |
| 4 | Review | Logout-all bypassed the auth context | `logoutAll()` in `AuthContext` |
| 5 | Playwright (test code) | Ambiguous selectors | Made exact; app behaviour was correct |

## After delivery (Nov 2026): fixes from first use
| Problem reported | Cause | Fix | Tests |
|---|---|---|---|
| A "Purchase" role couldn't be created or used | Only the 3 built-in roles existed. The admin panel, staff screen, staff filter and staff API accepted only `super_admin` / `admin`, so other roles were turned away | Custom roles: create, rename, delete, choose permissions (with starting points); any non-customer role is staff; the Staff screen lists every role | `test_custom_roles.py` (8): a custom Purchase role runs the whole purchase job (category, product, image, supplier, PO, receipt, payment, adjustment) and is refused orders, customers, settings, staff, reports, memberships, vouchers, audit, roles and the cart; role rules and audit. Browser: `custom-roles.spec.mjs` |
| Supplier GSTIN `29ABCDE1234F1ff` said "must be 15 characters" | One message for every format problem; the example in it (`29ABCDE1234F1Z5`) had a wrong check digit; the field's capitals style also hit the label and error | A precise message for each rule (the 14th character must be Z, …) in the form and on the server; valid example `29ABCDE1234F1ZW`; lower case accepted | `test_gstin_messages_say_exactly_what_is_wrong`, `test_supplier_form_returns_the_precise_gstin_message`, browser test types the bad GSTIN and then a lower-case good one |
| (found while testing the role) Empty menu headings for limited roles; role code shown instead of its name; an old "Build progress" card on the dashboard | Menu groups were drawn even with no visible items; the dashboard used the code; development leftover | Groups without items are hidden; role name shown; card removed | `custom-roles.spec.mjs` checks the buyer's menu and role name; admin and crawl suites re-run |
| `python -m app.seeds.demo_catalog` crashed on Windows | Linux-only font path | Uses the fonts bundled with the app | Re-run with the system fonts hidden: 19 products, 5 banners, 3 demo customers |

**Final runs:** backend **686/686**. Browser: the admin, staff, supplier, purchasing, full-page crawl (desktop + phone), error-state, voucher and reports suites (28 tests) plus the new custom-roles test, all passing. The courier flow (add partner → processing → packed → ship with AWB → in transit → out for delivery → delivered) was also walked in the browser on the demo shop with no errors.

## Phase 12 — security review, optimisation and deployment

### Security review (spec §22, OWASP Top 10)
| Item | How it was checked | Result |
|---|---|---|
| Dependencies | `pip-audit` against `requirements.lock` (exact pinned versions); `npm audit` | Pillow and opentelemetry-api advisories fixed (defects 1–2). Final: **no known vulnerabilities** (Python), **0 vulnerabilities** (npm) |
| Static analysis | `bandit -r app -ll` (12,300+ lines); pyflakes; ESLint | **No medium- or high-severity issues** after defect 13 |
| Password hashing, JWT, refresh tokens | Existing suites (Phases 1, 11) plus the new lockout tests | bcrypt-12, 15-min access tokens, rotating hashed refresh tokens with reuse detection, per-account lockout |
| RBAC and data isolation | Phase 11's sweep, generated from the route list: every admin route × guest/customer/unauthorised staff, plus an IDOR sweep | Unchanged, still green; it covers new routes automatically |
| Input validation / SQL injection | Pydantic on every input; ORM queries; the three hand-written GST statements are literal SQL with bound parameters; hostile-search tests | ✅ |
| Rate limiting | Per-IP limits (JSON 429 + `Retry-After`) plus per-account lockout. Rehearsal: **30 sign-in attempts, each with a different forged `X-Forwarded-For`, were cut off after 10**, because nginx overwrites the header and uvicorn trusts it only from nginx | ✅ |
| CORS | Allow-list; production refuses `*`, http and localhost; both env formats | ✅ |
| Uploads | Content-sniffed, re-encoded to WebP, metadata stripped, PNG/JPEG/WebP decoders only, 5 MB (API) / 6 MB (nginx, 413 tested with 7 MB); served with `default-src 'none'` and immutable caching | ✅ |
| Webhooks | HMAC over the raw body, one record per event id, payment fetched from Razorpay before "paid" (Phase 8 tests). Rehearsal: an online order with the gateway unreachable stayed **pending/pending**, never paid | ✅ |
| Audit logging | Security and financial events (Phases 1–11); failed sign-ins drive the lockout | ✅ |
| Environment / secrets | Production start-up guard (defect 11), live-checked: the API refused to start and listed 4 problems; `.env` files excluded from images and the zip | ✅ |
| Transport and headers | HSTS (once, from nginx), CSP, `X-Frame-Options DENY`, `nosniff`, Referrer- and Permissions-Policy, no `X-Powered-By`, `no-store` on the API; gzip everywhere except `/auth` answers (BREACH), all checked through nginx | ✅ |

### Performance (a year of data: 21,900 orders, 82,855 order lines, 17,520 invoices, 1,000 customers, 300 products)
`scripts/perf_seed.py` builds the dataset through the real API (then clones it over 365 days); `scripts/bench.py` reports the median of 5 runs and the number of SQL queries per call.

`tests/test_query_counts.py` (new) runs 27 endpoints at two data sizes. The query count may not grow with the data, and no endpoint may make more than 40 queries, so a future N+1 fails the build.

| Call | Before Phase 12 | After | Queries before → after |
|---|---|---|---|
| Store: product listing | 57 ms | 57 ms | 19 → 19 |
| Store: listing, price sort + filter | 65 ms | 61 ms | 18 → 18 |
| Store: search | 79 ms | 61 ms | 19 → 19 |
| Store: search suggestions | 12 ms | 11 ms | 2 → 2 |
| Store: home page | 66 ms | 61 ms | 34 → 34 |
| Customer: my orders | 21 ms | 20 ms | 8 → 9 |
| Customer: cart | 22 ms | 21 ms | 15 → 15 |
| Admin: dashboard | 347 ms | 157 ms (**2.2× faster**) | 19 → 19 |
| Admin: orders list | 188 ms | 32 ms (**5.9× faster**) | 8 → 9 |
| Admin: orders, status filter | 143 ms | 24 ms (**6.0× faster**) | 8 → 9 |
| Admin: orders, search | 115 ms | 189 ms | 5 → 5 |
| Admin: orders, date range | 93 ms | 22 ms (**4.2× faster**) | 8 → 9 |
| Admin: customers search | 15 ms | 15 ms | 5 → 5 |
| Admin: products | 25 ms | 25 ms | 7 → 7 |
| Admin: inventory | 24 ms | 25 ms | 8 → 8 |
| Admin: invoices register | 192 ms | 26 ms (**7.4× faster**) | 5 → 5 |
| Admin: payments | 87 ms | 15 ms (**5.8× faster**) | 4 → 4 |
| Report: sales by day (this month) | 48 ms | 30 ms | 5 → 5 |
| Report: sales by month (year) | 262 ms | 134 ms (**2.0× faster**) | 5 → 5 |
| Report: products (year) | 5,144 ms | 794 ms (**6.5× faster**) | 5 → 4 |
| Report: categories (year) | 5,239 ms | 574 ms (**9.1× faster**) | 6 → 4 |
| Report: customers (year) | 143 ms | 184 ms | 6 → 6 |
| Report: GST (year) | 1,705 ms | 289 ms (**5.9× faster**) | 6 → 9 |
| Report: P&L (year) | 328 ms | 151 ms (**2.2× faster**) | 11 → 11 |
| Report: inventory (year) | 160 ms | 149 ms | 9 → 9 |
| Export: products (year) Excel | 5,358 ms | 915 ms (**5.9× faster**) | 6 → 5 |
| Export: GST (year) PDF | 1,623 ms | 337 ms (**4.8× faster**) | 7 → 10 |

Medians of 5 runs on this sandbox (shared CPU), over the HTTP test client, including JSON encoding and gzip.

**One call got slower: the orders text search, 115 → 189 ms.**

- The benchmark's search term matches no order, which is the worst case.
- Every order's JSON contact fields must be checked whichever way the database reads the table.
- The new date index makes MySQL read the orders newest-first through the index, which costs 102 ms here, where a plain table scan costs 77 ms.
- Searches that match many orders are faster with the index, because the scan stops at the first page.
- Left as is. If staff search slows down as orders grow, the fix is a full-text index on the customer's name, email and phone.

The orders list makes one more query than before (8 → 9). That is the `selectin` load of the customers, which is what lets the list use the date index.

Page weight through nginx (production build, gzip): the home page HTML is 15.6 KB, or 3.7 KB compressed. Static JS chunks are served `immutable` for a year. Compression happens in nginx for pages and in the API for JSON.

### Deployment
| What | How it was verified | Result |
|---|---|---|
| Docker Compose stack (db, api, worker, web, nginx), Dockerfiles | `docker compose config` with a filled-in `.env` | Valid. **The images could not be built here:** this sandbox's network blocks every container registry (Docker Hub, GCR mirror, ECR Public, GHCR), so no base image can be pulled. Run `docker compose up -d --build` once on the server, then the smoke test |
| Production rehearsal of the same stack, without containers | API and worker from a venv built **only** from `requirements.lock`, started through `docker/entrypoint.sh`; the web app from exactly the files the image keeps (`npm ci`, build, `npm prune --omit=dev`); nginx from the real template; TLS for `shop.test`; `ENVIRONMENT=production` | Found defects 3 and 4 |
| Fresh install | Empty database → entrypoint ran migrations 0001–0011 and the seed → uvicorn (2 processes) | ✅ (the restart after the httpx failure also showed a half-finished first start recovers) |
| Post-deploy smoke test `frontend/scripts/prod-smoke.mjs` | Read-only mode, and `--write` (the full purchase path) through nginx/TLS in Chrome | **32/32** with `--write`; **20/20** read-only (run twice: before and after the restore drill) |
| Worker | Tests: a failing job doesn't stop the other, each keeps its own schedule, SIGTERM stops it cleanly. Rehearsal: it delivered the customer's email, and stopped on SIGTERM | ✅ |
| Backup and restore drill | `backup.sh`, then **drop the database and wipe the uploads** (the shop answers 500), then `restore.sh` | Counts and totals identical (13 orders / 9 products / 8 users / ₹3,640.00; 16 image files). Read-only smoke test 20/20 afterwards; restored images served. A backup with a changed byte was refused (checksum) |
| Unsafe production settings | Started the API with the test gateway, a short JWT secret, non-secure cookies and a localhost origin | Refused to start, listing all four |

### New and changed tests in Phase 12
- **Backend +20 (654 → 674):**
  - `test_hardening.py` (10): production guard, headers, upload CSP and caching, lockout, lockout reset, JSON 429, docs toggle, CORS env formats, gzip except auth, first-start super-admin password;
  - `test_worker.py` (3);
  - `test_reports.py` (2: several categories; GST B2B/B2C split);
  - `test_query_counts.py` (1: 27 endpoints × 2 sizes);
  - `test_product_images.py` (+1 decoder-restriction test; real TIFF, BMP and GIF files added to the rejection cases, which now have readable names).
- **E2E +1 (46 → 47):** payment gateway unreachable at checkout → customer lands on the saved order → pays from there.

## Phase 11 — complete testing: how the spec's testing requirements are covered

### Coverage measured (not estimated)
- **API routes:** a recorder in the test harness (`ROUTE_COVERAGE=file pytest`) lists every route the suite calls. **220 of 220 routes** are called (before Phase 11: 211 — the 9 missing ones now have tests in `test_route_gaps.py`).
- **Backend code lines** (pytest-cov): **96.0 %** of application code (9,568 of 9,969 statements), excluding the optional demo/E2E seed scripts. By area: API handlers 99.1 %, models 100 %, pricing engine 98.3 %, services 95.3 %, schemas 95.4 %, notifications 92.9 %, core 92.8 %, payments 85.6 % (the live Razorpay HTTP client), jobs 73.1 % (the `--loop` command-line wrappers).
- **Pages:** the crawl test opens **every page of the site** — 47 admin views (incl. every report and tab), 13 account pages, cart/checkout, 15 store pages — as staff, as a customer and as a guest, on a desktop **and** a phone screen.

### Traceability: spec section 25 → tests
| Spec requirement | Where it is tested |
|---|---|
| **Backend** — every API endpoint | All 220 routes called (route recorder); permission sweep calls every route as guest / customer / staff without permissions (`test_security.py`) |
| All CRUD operations | Each module's file: products, variants, images, categories/brands, suppliers, POs, plans, rules, vouchers, banners, pages, staff, addresses, delivery methods/PINs/partners, templates |
| Authentication | `test_auth.py` (register, login, refresh rotation and reuse detection, logout / logout-all, tampered / `alg:none` / expired / wrong-type tokens, deactivated users), `states.spec` (session ended elsewhere) |
| Role-based permissions | `test_rbac.py`; **every** admin route refuses customers and permission-less staff, every customer route refuses staff, every private route refuses guests (`test_security.py`); cost/profit hidden without `products.view_cost` / `reports.profit` (products, orders, inventory, reports, dashboard, exports) |
| Database relationships | `test_integrity.py` (FK restrict/cascade/set-null), deletes refused while referenced (categories, plans, suppliers, methods, partners), migration round-trip + `alembic check` every run (`test_system.py`) |
| Invalid inputs / validation errors | Parametrised validation tests in every module; consistent `{detail, code, errors[field,message]}`; hostile text in 12 search boxes (`test_security.py`) |
| Transaction rollback | `test_rollback.py`: failure injected just before COMMIT for order placement, goods receipt, membership activation, cancellation; gateway refusal during a refund — no order, stock, ledger, voucher use, number, invoice or message is left behind; `test_integrity.py` (registration) |
| Security | `test_security.py`: IDOR sweep (14 attempts on another customer's address, order, return, invoice PDF, membership, payment → 404), SQL / wildcard / markup / emoji input, mass assignment, markup in names → PDFs still render, **spreadsheet formulas neutralised in CSV/Excel**, security headers, clean JSON 500 without internals; `test_smtp.py` (email header injection); webhook signatures (`test_orders.py`); upload content sniffing (`test_product_images.py`) |
| **Frontend** — every form | E2E specs fill and submit every main form (product, plan, voucher, supplier, PO, receipt, address, checkout, return, template, offer, settings, staff, role permissions); server validation shown on the field (`states.spec`) |
| Every button / all navigation | Crawl opens every page from real routes; journey and module specs click through the main buttons (ship, refund, approve, pay, apply voucher, export…) |
| Modals and popups | Membership popup (promo / member modes, once per sign-in), confirm dialogs, edit dialogs; Escape and Cancel close without acting (`states.spec`) |
| Search and filtering | Store search, filters and sorting (`storefront.spec`), admin list searches and filters in every module spec |
| Responsive design | Crawl at 390 px wide: no page is wider than the screen; `mobile.spec` (Pixel 7) for shopping, checkout, tracking |
| API integration | Every E2E test runs against the real API and MySQL (no mocks) |
| Error messages | Server error → message + Try again that recovers; no connection → "Cannot reach the server"; field errors; 404 page; expired session → sign-in (`states.spec`) |
| Loading states | Skeletons while the API is slow, replaced by data (`states.spec`) |
| **Business logic** — purchase price | `test_purchasing.py` (line GST, discounts, CGST/SGST vs IGST, weighted average cost) |
| Sale price / GST / membership / voucher / combined / final payable | `test_pricing_engine.py`, `test_pricing_gst.py`, `test_coupons_pricing.py`, `test_spec_scenarios.py` |
| Stock calculation | `test_inventory.py`, `test_orders.py`; **ledger invariant** after every kind of movement (`test_spec_scenarios.py`) |
| Order / refund / invoice calculation | `test_orders.py`, `test_fulfilment.py` (credit notes sum exactly to the invoice), `test_reports.py` |
| **Membership scenarios 1–10** | 1–6, 8 (plans), 10: `test_memberships.py::test_1…test_10`; 7: `test_different_plans_and_rule_priority`; 8 (orders): `test_membership_discount_change_after_an_order_never_touches_it`; 9: `test_membership_and_voucher_combination` |
| **Price scenarios 1–15** | Engine: `test_pricing_engine.py` (numbered 1–15); through the API and database: 5 % / 18 % throughout, **12 % and 28 %** in `test_12_and_28_percent_gst_once_allowed`, invalid/expired vouchers in `test_voucher_who_and_when_rules`, MRP protection and rounding in `test_quote_rounding_inclusive_and_shipping` |
| **End-to-end test** (spec's 16 steps) | `journey.spec.mjs` — one browser test, every step in order: admin creates product and plan in the UI → customer registers, signs out, signs in → popup → buys membership online → cart with member price → voucher → GST for the address → pays → order → stock 20 → 18 → ships, invoice PDF → admin order page → dashboard and reports (₹855.00 net, ₹760 cost, membership ₹299, voucher ₹45) |

## Phase 10 coverage
- **Notifications:** welcome on registration with the offer consent stored; email HTML escaped (no injection from names); retries with back-off, permanent failures, max attempts, store-wide email/SMS switches and template off-switches; full order lifecycle (confirmed, payment, shipped, delivered, cancelled, refund) queued in the same transaction — a rolled-back order sends nothing; Twilio and MSG91 request formats (mock HTTP), Indian number formatting, DLT template id; template editing (unknown placeholders rejected, SMS length limit) and test send; customer inbox (own only, unread count, read one / all); offers: audience (all, members, non-members, one plan) with consent rules and counts; membership expiry reminder and expired notice sent once each by the job.
- **Reports (exact figures):** sales by day/month/year with zero rows for quiet periods, cancelled orders excluded, refunds by date issued; product-, category- and customer-wise sales net of returns (taxable ₹476.19, cost ₹360, profit ₹116.19 — matching the P&L); GST rate-wise and HSN equal invoices minus credit notes to the paisa, membership fee GST (₹1,180 → ₹1,000 + ₹180), input GST from goods receipts, estimated net payable, B2B/B2C split; purchases per supplier with amount owed; inventory movements and value; voucher uses and uses given back on cancellation; dashboard tiles and charts; date validation (range order, 5-year cap, daily rows ≤ 400 days, unknown report 404).
- **Exports:** CSV (UTF-8 BOM, totals row), Excel (numbers with ₹ formats, readable by openpyxl), PDF (valid, multi-section) for sales, products, GST, P&L and inventory.
- **Access:** customers get 403 on dashboard/reports/exports; signed-out 401; an Admin with `reports.view` but not `reports.profit` can't open P&L or purchases (API and export 403), and sees no cost, profit, margin, stock value or average cost in reports, CSV or dashboard.
- **E2E (browser):** customer opts in at sign-up → bell shows 1 → order → 2 unread → opening one marks it read and goes to the order → mark all read → turn off SMS offers; staff edit a template (unknown placeholder refused), send a test email, send an in-app offer that reaches a customer, use the delivery log ("send queued now", search); dashboard shows all 14 figures and charts; product report shows cost and profit; CSV, Excel and PDF downloads with dated file names; an Admin without profit access sees no P&L, purchases, profit tiles or profit columns.

## Phase 9 coverage
- **Delivery methods:** the migrated "Standard delivery" (₹40, free from ₹499) is the default; a second method (Express ₹99, 1 day, no COD) changes the delivery charge, total and estimate; COD refused for it (422); a switched-off method can't be used (checkout blocked); used methods can't be deleted (409); validation (negative charge, latest day before earliest); only one default; the default must be active; at least one delivery method or store pickup must stay on.
- **PIN codes:** invalid PINs rejected; unrestricted by default; with "deliver only to listed PIN codes" on, unlisted addresses can't check out (quote issue + 409 on placing) while pickup still works; bulk add/update; per-PIN COD off (COD refused, 422) and extra days (estimate 3–6 days stored on the order); public PIN check; delete.
- **Delivery partners and shipments:** tracking-link validation (https and `{tracking}`), duplicate names; shipping only packed home-delivery orders, with partner + tracking number (pickup orders → 409); tracking link built from the partner template; updates in order (in transit → out for delivery → delivered; nothing after delivered → 409); delivered records cash on delivery as paid; partners with shipments can't be deleted; shipments list search; customers see partner, tracking and updates but not staff actions.
- **Returned to sender:** cancels the order, puts stock back, refunds the online payment through the gateway and issues a credit note equal to the invoice.
- **GST invoices:** issued at dispatch (default: shipped, or collected for pickup) or at confirmation (setting: COD orders on placing, online orders only after verified payment); gap-free numbers `INV/2026-27/00001…`; manual "issue now" is idempotent and refused for unpaid orders; lines and totals equal the order exactly (item + delivery line, CGST/SGST intra-state, IGST inter-state with the customer's state as place of supply); seller and buyer GSTIN frozen — renaming the company later doesn't change issued invoices; PDF download (customer: own only, 404 otherwise; staff register with search and totals; 403 for customers).
- **Credit notes:** on cancellation after invoicing (item + delivery charge), on returns (exact shares of each invoice line), and on returned-to-sender; all credit notes for an order add up exactly to the invoice — total, taxable value, CGST and SGST to the paisa — after a 1-unit return followed by a 2-unit return.
- **Returns:** only for delivered orders, within the return window (7 days default; 30 tested; 0 = returns off), not for products marked non-returnable, at most what was delivered and not already returned, one open return at a time, "other" needs details; refund worked out from the order (₹250 of ₹750, then the remaining ₹500); delivery charge refunded when everything comes back (setting on: ₹290; off: ₹250); approve → receive (resaleable back into stock at its original cost; damaged not restocked) → refund; steps can't be skipped (409); online refunds through the gateway, COD refunds need method and reference; order becomes Returned when everything is back; reject needs a reason; customers cancel only before approval; other customers 404; staff filters (open, status, search); permission `returns.manage`.
- **Other:** amount in words (Indian system, paise) and ₹ grouping; verified-purchase badge on reviews after delivery; shipping report (shipments by status and partner, late, delivery charges charged/waived/collected by method, pickups; invalid range 422; `shipping.manage` only).
- **E2E (browser):** staff add a delivery partner, process → pack → ship with AWB (invoice issued, PDF downloaded) → out for delivery → delivered (cash recorded); customer sees tracking (link to the partner), downloads the invoice, returns one pack; staff approve → mark resaleable → refund by UPI (reference required) → credit note; customer sees the refund and the credit note. Product page PIN check; checkout delivery options change the estimate and total, and COD is blocked for a method without it. Phone: order page with tracking, invoice and return button without sideways scrolling.

## Phase 8 coverage
- **Cart:** set/remove items, quantity can't exceed free stock (409/422 with "Only 1 …"), whole units for pieces, unknown items 404, customers only (401 signed out, 403 staff), guest browser cart priced by the server with picture and link (no cost data), merge at sign-in capped at stock and skipping items no longer sold, vouchers applied only when they work right now (minimum purchase message), removal.
- **Placing an order (one transaction, stock rows locked):** empty cart refused; **price changed between cart and order → 409 with the new total, nothing created**; stock gone meanwhile → 409; a voucher that stopped working → 409; delivery needs one of the customer's own addresses (someone else's → 404); store pickup (no shipping, store's state as place of supply); COD limit and switched-off methods; complete snapshot (address, contact, membership, voucher, every line's MRP/price/discounts/GST/HSN, purchase cost for profit, full engine output, engine version); voucher redeemed and linked to the order; cart emptied; audited.
- **Stock:** COD deducts at once with a ledger row; online orders reserve and only become a sale when the payment is verified; **two customers racing for the last unit: exactly one order** (the other gets 409), never oversold.
- **Payments (never trusting the browser):** the payment window opens a gateway order for the exact amount (reopening reuses it); verification checks the signature **and** fetches the payment from the gateway; forged signature → 400; correctly signed payment for a smaller amount → 409 mismatch, order stays unpaid; declined payment → 409; repeat verification is harmless; another customer can't verify, see or pay someone's order (404); failed payment recorded, retry gets a fresh gateway order; payment history for the customer.
- **Webhooks:** bad signature → 400; `payment.captured` confirms the order; the same event id twice → "duplicate"; a webhook with the wrong amount doesn't confirm anything; `payment.failed` marks the attempt failed; refund events; production Razorpay client tested against a mock Razorpay API (Basic auth, paise, webhook secret separate from key secret).
- **Expiry:** unpaid online orders past the payment window are cancelled (on listing/placing and by `python -m app.jobs.expire_orders`): reservation and voucher use given back; money arriving afterwards flags the order "needs attention" for a refund instead of reviving it.
- **Cancellation and refunds:** customers cancel while awaiting payment or confirmed (not once processing); staff up to packed; stock restored, voucher released, paid online amounts refunded through the gateway automatically; staff refunds partial or full, never more than paid; COD refunds need a method and (for UPI/bank) a reference; a full refund of a delivered order sets it to Refunded.
- **Fulfilment:** confirmed → processing → packed → shipped → out for delivery → delivered (pickup: packed → collected); invalid jumps → 409; delivering a COD order records the cash payment; full status history with notes; staff actions audited.
- **Lists and permissions:** customer list with status tabs and stats; admin filters by search (order no., name, email, phone), status, payment status, method, date range (store's calendar days), customer, needs-attention; dashboard summary; `orders.manage` / `payments.manage` enforced; purchase cost and profit only with `products.view_cost`; customers get 403 on staff endpoints and staff can't use carts.
- **Production safety:** the API refuses to start in production with the test gateway or without the Razorpay keys and webhook secret.
- **Memberships paid online:** pending membership request paid through the gateway activates it; another customer → 404; paying twice → 409.
- **E2E (browser):** guest adds from the product page → cart (₹500 free shipping, ₹290 with ₹40 shipping) → sign up, cart carried over → checkout adds an address → online payment fails → order waits for payment → pay again by card → confirmed, tracked, payment history shows both attempts. Voucher and COD with store pickup (₹260 → ₹220) → staff search, cost/profit visible, processing → packed → collected (cash recorded) → part refund (UPI reference required) → customer sees tracker and refund; customer cancels a new order. Phone: add to cart, cart and checkout without sideways scrolling.

## Phase 7 coverage
- **Visibility:** only active products in active categories with a current price are shown; drafts, deleted products and products in hidden categories never appear (listing, search, details, cards, wishlist, related); purchase cost, average cost and margin never appear in any storefront response.
- **Cards:** price incl. GST worked out by the server (₹1,000 + 18 % = ₹1,180), MRP, whole-percent discount rounded down (21 %), availability (in stock / "Only 3 left" / out of stock), multi-option products priced "from" the cheapest option, rating; member prices: signed-out shoppers see the best plan offer ("Gold members pay ₹1,062"), members see their own price, both can be turned off in Settings.
- **Search:** product name, brand, category and variant SKU; every word must match; case-insensitive; `%` and `_` are literal; hidden categories excluded; relevance ordering; suggestions need 2+ characters.
- **Filters & facets:** category and subcategory, brand (several), price range, in stock, rating, featured; each facet ignores its own filter; counts per brand and category; price range; unknown/hidden category → 404; invalid sort → 422.
- **Sorting & pages:** price both ways, name, discount; out-of-stock products always last; pages don't overlap.
- **Product details:** breadcrumbs, specs, GST breakdown, every plan's member price, option availability, related products from the same subcategory first, 404 for hidden products.
- **Reviews:** one per customer per product; pending until approved (or published straight away if the store doesn't moderate); public name "Asha R."; average, count and distribution recalculated on approve / reject / edit / delete; rejection needs a reason the customer sees; staff can't review; reviews can be switched off; moderation is audited.
- **Wishlist, recently viewed, compare:** idempotent add, removal, products taken off sale disappear; signed-in history newest first, trimmed, clearable; guests keep theirs in the browser; cards by id keep order; comparison of up to 4 with specs.
- **Banners & pages:** link must be a site path or https:// (javascript:, //host and http:// refused); date order; image re-encoded to WebP; only live banners (active, within dates) on the homepage; info pages editable, can be hidden, audited, starter text restored by the seed; `content.manage` required.
- **Homepage:** headline from Settings, categories with counts, featured (topped up with best rated), new arrivals, membership section on/off.
- **E2E (browser):** search suggestions → results, in-stock filter, price sort and range via the URL, clearing filters, category → subcategory, option switch changes price and stock, GST breakdown, related products, wishlist sends signed-out shoppers to sign-in, customer saves to wishlist (header count), writes a review (waiting), compares two products, sees wishlist and recently viewed in the account; staff publish the review → rating 4.0 on the product; staff create a banner (bad link refused, image upload) that shows on the homepage and edit the About page (live preview, footer link); on a phone: category menu, filters dialog, search, no sideways scrolling.

## Phase 6 coverage
- **Pricing engine (pure, no database) — the spec's 15 price scenarios:** GST at 5, 12, 18 and 28 % (12/28 are no longer default slabs but the engine supports any rate); GST-inclusive (tax extracted: ₹1,180 → ₹1,000 + ₹180, never added twice) and exclusive; intra-state CGST + SGST with no lost paisa (₹0.05 → 0.03 + 0.02) and inter-state IGST; percentage and fixed vouchers; invalid and expired vouchers; discounts larger than permitted (capped at the sale value and the voucher's maximum; membership + voucher never exceed the sale value); MRP protection (a line above MRP blocks checkout when the store enforces it; a member price can bring it under); decimal rounding (3 × ₹33.33 at 18 % = ₹117.99; ₹99.99 incl. → ₹84.74 + ₹15.25; ₹10 over three equal lines = 3.34 + 3.33 + 3.33; 1.5 kg quantities; round-off line).
- **Splitting money:** 300 random cases prove pro-rata splits always add up exactly and never give a line more than its value.
- **Membership in the engine:** rule priority, the plan's per-order cap split pro-rata, member price rules (₹700 → ₹826 incl. GST).
- **Stacking (membership scenario 9):** stackable voucher applied after the member discount (₹1,000 − ₹100 − 10 % = ₹810 + GST = ₹955.80); a non-stackable voucher with "best for customer" picks whichever saves more (₹150 voucher beats ₹100 membership, ₹50 doesn't); store settings "voucher replaces membership" and "reject voucher"; no conflict when there is no member discount.
- **Voucher rules against the database:** code normalisation and case-insensitive use; 9 invalid-form cases with field-specific errors; plan restriction implies members-only; editing (audited, code locked once used), soft delete (code stays reserved); list status filters (active / scheduled / expired / used up / inactive); not yet started, expired, paused, total limit reached, already used by this customer, first-order only, members only, wrong plan, signed out; minimum purchase ("Add ₹702.01 more"); product and category / subcategory restrictions; free-shipping vouchers.
- **Redemption:** per-customer and total limits; release gives a use back (idempotent); **12 customers racing for the last 5 uses get exactly 5** (row lock + conditional update).
- **Quote API:** signed-out pricing (no membership, vouchers need sign-in); spec example ₹1,180; purchase cost never exposed; problems listed per item (unavailable, deleted, fractional pieces, out of stock) with duplicates merged; place of supply from the customer's address (another customer's address → 404) or the staff calculator's state; shipping charge, free-shipping threshold and shipping GST from Settings; round-off setting; staff calculator pricing as a chosen customer; staff browsing the shop priced as guests; "My coupons" lists only vouchers the store shows, with whether each can be used now.
- **Permissions:** voucher admin needs `coupons.manage`; the calculator needs `products.manage` or `coupons.manage`; customers get 403 on staff endpoints.
- **E2E (browser):** voucher form validation (value over 100 %, expiry before start), code saved upper-case, calculator as guest (₹1,180, CGST/SGST ₹90 each) → as a Gold member (₹1,062) → stackable voucher (₹955.80) → non-stackable ₹150 voucher replaces membership (₹1,003) → invalid code leaves the price alone → delivery to Maharashtra switches to IGST; voucher list summaries; customer's My coupons; an Admin with product rights only sees the calculator but not voucher management.

## Phase 5 coverage
- **Member pricing (pure functions):** rule priority product › subcategory › category › plan default; percentage, fixed and "member price" rules with half-up rounding; a discount never exceeds the sale value and a member price above sale value gives nothing; **spec example** (MRP ₹1,500, sale ₹1,000, GST 18 % exclusive): normal ₹1,180, members at 5/10/15 % pay ₹1,121 / ₹1,062 / ₹1,003; a GST-inclusive member price extracts GST (₹900 → ₹762.71 + ₹137.29); MRP is never changed.
- **Plans:** codes generated from names (with de-duplication), fee GST split (₹999 incl. 18 % = ₹846.61 + ₹152.39), 7 invalid cases (discount > 100 %, GST rate not allowed in Settings, end before start, bad colour, zero duration, negative fee, duplicate name), deletion blocked once anyone has joined, per-plan member/pending/revenue stats.
- **Rules on real products:** three plans with different defaults; Gold with a category rule (20 %), a subcategory rule (25 %, wins) and a product rule (₹700 member price, wins; must be below the sale value); removing a rule falls back to the next level; other plans unaffected; inactive plans left out of the product view unless requested; 5 invalid rule cases.
- **Spec scenarios:** (1) customer without membership; (2) request → staff record the counter payment (wrong amount and missing UPI reference rejected; the customer can't activate it; can't activate twice); (3) an active member can't buy a lower plan or renew early; (4) expiry (expired membership drops off, popup returns to promo, can join again); (5) **upgrade with prorated credit** for the unused part, old plan marked "upgraded"; (6) **renewal** within the window starts exactly when the current period ends, and takes over when it does; (7) different plans and discounts; (8) **plan changes don't rewrite existing memberships** (fee and discount are snapshotted); (10) **cancellation with refund** (prorated suggestion, capped at what was paid, refund method required, revenue reduced). Scenario 9 (membership + voucher) needs vouchers and is tested in Phase 6.
- **Also:** free plans activate immediately; one open request per customer, which only that customer can cancel; eligibility (minimum orders, mobile number) and availability dates; inactive plans hidden; staff can't buy plans but can grant complimentary ones (not to staff, not twice); member search and filters; popup modes promo / member / expiring, the on/off and "show to members" settings, never shown to staff; the demo-plan seed is idempotent; admin endpoints refuse customers and admins without `memberships.manage`.
- **E2E (browser):** plan form validation, fee split shown from the API, product rule via product search (rejected at sale value, accepted at ₹700), member prices on the product page, public plans page signed out, promo popup after sign-up shown once per sign-in, request with the amount shown, staff payment with reference and amount checks, member popup, upgrade with credit, cancellation with refund.

## Phase 4 coverage
- **Numbering:** Indian financial year boundaries (31 Mar / 1 Apr), gap-free per type and year (PO, GRN, PAY, PRN, SUP), **12 concurrent creations get 1–12 with no gaps or duplicates**.
- **Suppliers:** auto codes, GSTIN checksum and state match, phone/email normalisation, duplicate GSTIN/name, 6 invalid cases, updates re-check GSTIN vs state, delete only without history, balance (opening + received − returned − paid; advances show as negative).
- **Purchase orders & GST:** intra-state CGST/SGST per line with half-up rounding and no lost paisa, inter-state IGST, server preview saves nothing, 7 validation cases (duplicate line, discount > line, fractional pcs, zero qty, unknown product, disallowed GST rate, non-numeric cost), draft-only editing/deletion, place, cancel (nothing received) vs close (partly received), inactive supplier blocked.
- **Receiving:** draft GRN changes nothing; confirm adds stock, writes the ledger, updates **weighted average cost** ((20 × 200 + 4 × 190) / 24 = 198.3333) and optionally the product's purchase cost (with price history; sale value and MRP untouched); no over-receipt; a stale draft is re-checked under lock at confirm time; partial → received status.
- **Payments:** only against received value (not the order total), overpayment refused, UPI/bank/cheque need a reference, no future dates, wrong supplier refused, part-paid → paid, advances allowed.
- **Purchase returns:** limited to received − returned, valued at the actual received cost, reduce stock and the amount owed, **all-or-nothing** when one line lacks stock.
- **Inventory:** stock status (ok/low/out) and filters, valuation summary (20 × 200 + 7.5 × 48 = ₹4,360), adjustments with reason rules (damaged/expired/lost only out; found only in; notes required for other/count correction), never below zero or reserved stock, decimals for weighed units, average cost on found stock, ledger newest-first that reconciles to the stock figure, cost/valuation hidden without `products.view_cost`, per-permission access.

## Phase 3 coverage
- **GST arithmetic (pure unit tests, no DB):** exclusive and inclusive pricing at 0/5/12/18/28/40 %, GST never added twice, CGST+SGST split never loses a paisa, half-up rounding, taxable + GST always equals the gross for 35 awkward value/rate pairs, MRP-protection flag, saving vs MRP, margin on taxable value.
- **Categories & brands:** two-level tree with ordering and search, no third level, no self-parent, per-level duplicate names, default GST/HSN validation against settings, slug changes, audit, delete blocked while products/subcategories exist, soft delete frees name and slug, brand search/status/product counts, read access for product editors without edit access.
- **Products:** simple and variant products, independent purchase cost / sale value / MRP, opening stock written to the stock ledger, 19 validation cases (HSN, GST rate not in allowed list, unit, references, sale > MRP, decimals, negative cost, SKU format, barcode check digit, whole-number stock for "pcs", non-numeric input → 422), subcategory must belong to category, fractional stock for kg, unique SKU/barcode/product code, **MRP ceiling** for GST-exclusive prices (and switchable in settings), changing GST rate re-checks MRP, default price mode from settings, activation rules.
- **Purchase cost visibility:** hidden from admins without `products.view_cost` in detail, list, history and preview; they can't set it; their price edits keep the existing cost; granting the permission reveals it.
- **Prices:** every change adds a history row with exactly one current price, no-op saves add nothing, audit includes before/after, MRP is never overwritten, the **database itself rejects sale > MRP** even if application checks are bypassed.
- **Variants:** add (requires attributes; converts simple products), duplicate attributes rejected, can't delete with stock / last variant / last active variant, deleted SKUs stay reserved.
- **List:** search by name, SKU, barcode; filters by category (incl. subcategory), brand, status, featured, stock in/low/out; sort by name, price, stock; pagination; price range and stock status per row.
- **Images:** multi-upload converted to WebP with 400 px thumbnails and a 1600 px cap, **EXIF/GPS stripped**, primary/reorder/alt text/variant link, delete removes files and promotes the next image, SVG/GIF/corrupt/too-small files rejected with nothing left on disk, per-product limit from settings, brand logos.

## Phase 2 coverage
- **Staff:** create/login, duplicate email and phone, role/password validation, permission required (admin and customer refused), search, role/status filters, sort, pagination and page-size cap, LIKE-wildcard escaping, customers never listed as staff, deactivation and role change **revoke existing sessions**, self-lockout prevention, delegated admins can't touch Super Admins (create/edit/reset/delete/promote), password reset signs the user out, soft delete frees email/phone, no password data in responses.
- **Customers:** list/search by name/email/phone, staff excluded, joined-date range and invalid range, detail with addresses, 404 for unknown, deactivation signs the customer out and blocks login, reactivation, reason recorded in the audit log, permission required (and revocable).
- **Settings:** grouped metadata, permission required, normalisation (trim, upper-case GSTIN/PAN, lower-case email), **GSTIN format + check digit + state match**, PAN-in-GSTIN match, 10 invalid company cases, all-or-nothing saves, 11 typed-validation cases (bool/int/decimal/choice/required, ranges), decimal stored at 2 dp, unknown group 404, registration toggles take effect on sign-up, public endpoint exposes only public keys.
- **Logo upload:** stored under a random name, served, replaces and deletes the old file, removal; rejects SVG with script, PHP disguised as PNG, GIF and EXE by **file content** (not extension); size limit; permission required; logo URL can't be set to an external URL through the settings API.
- **Audit log:** permission required, newest-first with actor details, filters (exact action, module prefix, actor search, date range, invalid range), pagination without overlap, action list, read-only (POST/DELETE → 405).

## Backend test cases (674)

| File | Test | Result |
|---|---|---|
| test_addresses.py | `test_address_crud` | ✅ Passed |
| test_addresses.py | `test_only_one_default_address` | ✅ Passed |
| test_addresses.py | `test_deleting_default_promotes_another` | ✅ Passed |
| test_addresses.py | `test_customer_cannot_touch_another_customers_address` | ✅ Passed |
| test_addresses.py | `test_address_validation[pincode-12345]` | ✅ Passed |
| test_addresses.py | `test_address_validation[pincode-012345]` | ✅ Passed |
| test_addresses.py | `test_address_validation[pincode-56000A]` | ✅ Passed |
| test_addresses.py | `test_address_validation[state_code-99]` | ✅ Passed |
| test_addresses.py | `test_address_validation[state_code-AB]` | ✅ Passed |
| test_addresses.py | `test_address_validation[phone-123]` | ✅ Passed |
| test_addresses.py | `test_address_validation[line1-x]` | ✅ Passed |
| test_addresses.py | `test_address_validation[full_name-]` | ✅ Passed |
| test_addresses.py | `test_address_requires_auth` | ✅ Passed |
| test_audit.py | `test_audit_requires_permission` | ✅ Passed |
| test_audit.py | `test_lists_newest_first_with_actor` | ✅ Passed |
| test_audit.py | `test_filters` | ✅ Passed |
| test_audit.py | `test_pagination_and_actions_list` | ✅ Passed |
| test_audit.py | `test_audit_log_is_read_only_via_api` | ✅ Passed |
| test_auth.py | `test_register_creates_customer_and_returns_tokens` | ✅ Passed |
| test_auth.py | `test_register_cannot_escalate_role` | ✅ Passed |
| test_auth.py | `test_register_duplicate_email_is_case_insensitive` | ✅ Passed |
| test_auth.py | `test_register_duplicate_phone` | ✅ Passed |
| test_auth.py | `test_register_validation_errors[payload0-full_name]` | ✅ Passed |
| test_auth.py | `test_register_validation_errors[payload1-email]` | ✅ Passed |
| test_auth.py | `test_register_validation_errors[payload2-password]` | ✅ Passed |
| test_auth.py | `test_register_validation_errors[payload3-password]` | ✅ Passed |
| test_auth.py | `test_register_validation_errors[payload4-password]` | ✅ Passed |
| test_auth.py | `test_register_validation_errors[payload5-phone]` | ✅ Passed |
| test_auth.py | `test_register_validation_errors[payload6-phone]` | ✅ Passed |
| test_auth.py | `test_register_validation_errors[payload7-full_name]` | ✅ Passed |
| test_auth.py | `test_register_respects_registration_setting` | ✅ Passed |
| test_auth.py | `test_login_success_updates_last_login` | ✅ Passed |
| test_auth.py | `test_login_wrong_password_and_unknown_email_look_identical` | ✅ Passed |
| test_auth.py | `test_inactive_user_cannot_login` | ✅ Passed |
| test_auth.py | `test_soft_deleted_user_cannot_login` | ✅ Passed |
| test_auth.py | `test_staff_login_returns_role_and_permissions` | ✅ Passed |
| test_auth.py | `test_me_requires_valid_token` | ✅ Passed |
| test_auth.py | `test_tampered_token_rejected` | ✅ Passed |
| test_auth.py | `test_alg_none_token_rejected` | ✅ Passed |
| test_auth.py | `test_expired_token_rejected` | ✅ Passed |
| test_auth.py | `test_refresh_token_cannot_be_used_as_access_token` | ✅ Passed |
| test_auth.py | `test_refresh_rotates_cookie_and_returns_new_access_token` | ✅ Passed |
| test_auth.py | `test_refresh_token_reuse_revokes_whole_family` | ✅ Passed |
| test_auth.py | `test_refresh_via_body_for_native_clients` | ✅ Passed |
| test_auth.py | `test_refresh_without_token_or_with_garbage` | ✅ Passed |
| test_auth.py | `test_refresh_rejected_for_deactivated_user` | ✅ Passed |
| test_auth.py | `test_logout_revokes_refresh_and_clears_cookie` | ✅ Passed |
| test_auth.py | `test_logout_all_invalidates_existing_access_tokens` | ✅ Passed |
| test_auth.py | `test_change_password_flow` | ✅ Passed |
| test_categories_brands.py | `test_category_tree_with_subcategories` | ✅ Passed |
| test_categories_brands.py | `test_only_two_levels` | ✅ Passed |
| test_categories_brands.py | `test_duplicate_names_per_level` | ✅ Passed |
| test_categories_brands.py | `test_category_validation` | ✅ Passed |
| test_categories_brands.py | `test_update_rename_changes_slug_and_audits` | ✅ Passed |
| test_categories_brands.py | `test_delete_category_rules` | ✅ Passed |
| test_categories_brands.py | `test_brands_crud_search_and_delete_rules` | ✅ Passed |
| test_categories_brands.py | `test_permissions` | ✅ Passed |
| test_categories_brands.py | `test_catalog_options_come_from_settings[/api/v1/admin/catalog/options]` | ✅ Passed |
| test_categories_brands.py | `test_brand_options_lists_every_brand_unpaginated` | ✅ Passed |
| test_coupons_pricing.py | `test_coupon_create_normalises_and_validates` | ✅ Passed |
| test_coupons_pricing.py | `test_plan_restriction_implies_members_only` | ✅ Passed |
| test_coupons_pricing.py | `test_update_delete_and_audit` | ✅ Passed |
| test_coupons_pricing.py | `test_list_status_filters` | ✅ Passed |
| test_coupons_pricing.py | `test_coupon_admin_permissions` | ✅ Passed |
| test_coupons_pricing.py | `test_quote_signed_out_and_spec_example` | ✅ Passed |
| test_coupons_pricing.py | `test_quote_rounding_inclusive_and_shipping` | ✅ Passed |
| test_coupons_pricing.py | `test_quote_problem_items` | ✅ Passed |
| test_coupons_pricing.py | `test_place_of_supply_from_address` | ✅ Passed |
| test_coupons_pricing.py | `test_voucher_who_and_when_rules` | ✅ Passed |
| test_coupons_pricing.py | `test_voucher_value_rules` | ✅ Passed |
| test_coupons_pricing.py | `test_free_shipping_voucher` | ✅ Passed |
| test_coupons_pricing.py | `test_membership_and_voucher_combination` | ✅ Passed |
| test_coupons_pricing.py | `test_members_only_and_plan_vouchers_for_members` | ✅ Passed |
| test_coupons_pricing.py | `test_member_cap_per_order_and_staff_quote_as_customer` | ✅ Passed |
| test_coupons_pricing.py | `test_redeem_limits_and_release` | ✅ Passed |
| test_coupons_pricing.py | `test_my_coupons` | ✅ Passed |
| test_coupons_pricing.py | `test_concurrent_redemptions_never_exceed_the_limit` | ✅ Passed |
| test_coupons_pricing.py | `test_product_picker_open_to_voucher_and_membership_staff` | ✅ Passed |
| test_customers_admin.py | `test_admin_lists_and_searches_customers` | ✅ Passed |
| test_customers_admin.py | `test_staff_are_not_listed_as_customers` | ✅ Passed |
| test_customers_admin.py | `test_joined_date_filter` | ✅ Passed |
| test_customers_admin.py | `test_customer_detail_includes_addresses` | ✅ Passed |
| test_customers_admin.py | `test_deactivating_customer_blocks_access_immediately` | ✅ Passed |
| test_customers_admin.py | `test_customer_admin_requires_permission` | ✅ Passed |
| test_fulfilment.py | `test_amount_in_words_and_indian_grouping` | ✅ Passed |
| test_fulfilment.py | `test_default_method_seeded_and_methods_change_the_price` | ✅ Passed |
| test_fulfilment.py | `test_method_validation_and_safeguards` | ✅ Passed |
| test_fulfilment.py | `test_pincode_serviceability` | ✅ Passed |
| test_fulfilment.py | `test_partners_validation` | ✅ Passed |
| test_fulfilment.py | `test_ship_track_deliver_and_invoice_at_dispatch` | ✅ Passed |
| test_fulfilment.py | `test_returned_to_sender_cancels_restocks_refunds_and_credits` | ✅ Passed |
| test_fulfilment.py | `test_invoice_contents_frozen_and_pdf` | ✅ Passed |
| test_fulfilment.py | `test_interstate_online_invoice_on_payment_and_manual_generation` | ✅ Passed |
| test_fulfilment.py | `test_cancel_after_invoice_issues_credit_note` | ✅ Passed |
| test_fulfilment.py | `test_return_rules_and_window` | ✅ Passed |
| test_fulfilment.py | `test_partial_then_full_return_amounts_credit_notes_stock` | ✅ Passed |
| test_fulfilment.py | `test_full_return_refunds_delivery_charge_cod_needs_method` | ✅ Passed |
| test_fulfilment.py | `test_return_reject_cancel_and_permissions` | ✅ Passed |
| test_fulfilment.py | `test_verified_purchase_and_shipping_report` | ✅ Passed |
| test_hardening.py | `test_production_settings_must_be_safe` | ✅ Passed |
| test_hardening.py | `test_security_and_cache_headers` | ✅ Passed |
| test_hardening.py | `test_uploaded_files_are_cached_long_and_cannot_run_scripts` | ✅ Passed |
| test_hardening.py | `test_account_locks_after_repeated_wrong_passwords` | ✅ Passed |
| test_hardening.py | `test_failures_before_a_successful_sign_in_do_not_count` | ✅ Passed |
| test_hardening.py | `test_rate_limit_answers_in_the_standard_error_format` | ✅ Passed |
| test_hardening.py | `test_docs_can_be_switched_off` | ✅ Passed |
| test_hardening.py | `test_cors_origins_from_the_environment_in_both_documented_forms` | ✅ Passed |
| test_hardening.py | `test_json_is_compressed_except_auth_responses` | ✅ Passed |
| test_hardening.py | `test_first_production_start_refuses_the_default_super_admin_password` | ✅ Passed |
| test_integrity.py | `test_role_with_users_cannot_be_deleted` | ✅ Passed |
| test_integrity.py | `test_deleting_user_cascades_children_and_nulls_audit` | ✅ Passed |
| test_integrity.py | `test_address_fk_rejects_unknown_user` | ✅ Passed |
| test_integrity.py | `test_registration_rolls_back_when_a_later_step_fails` | ✅ Passed |
| test_integrity.py | `test_login_rate_limit` | ✅ Passed |
| test_integrity.py | `test_sql_injection_attempt_is_harmless` | ✅ Passed |
| test_inventory.py | `test_stock_list_statuses_and_filters` | ✅ Passed |
| test_inventory.py | `test_summary_and_valuation` | ✅ Passed |
| test_inventory.py | `test_costs_hidden_without_permission` | ✅ Passed |
| test_inventory.py | `test_adjustments_in_out_and_rules` | ✅ Passed |
| test_inventory.py | `test_adjustment_in_uses_cost_for_average` | ✅ Passed |
| test_inventory.py | `test_ledger_history_and_filters` | ✅ Passed |
| test_inventory.py | `test_variant_search_for_pickers` | ✅ Passed |
| test_inventory.py | `test_inventory_permissions` | ✅ Passed |
| test_memberships.py | `test_rule_priority_most_specific_wins` | ✅ Passed |
| test_memberships.py | `test_unit_discount[rule0-1000-100.00]` | ✅ Passed |
| test_memberships.py | `test_unit_discount[rule1-99.99-12.50]` | ✅ Passed |
| test_memberships.py | `test_unit_discount[rule2-1000-75.00]` | ✅ Passed |
| test_memberships.py | `test_unit_discount[rule3-1000-1000.00]` | ✅ Passed |
| test_memberships.py | `test_unit_discount[rule4-1000-200.00]` | ✅ Passed |
| test_memberships.py | `test_unit_discount[rule5-1000-0.00]` | ✅ Passed |
| test_memberships.py | `test_unit_discount[rule6-1000-1000.00]` | ✅ Passed |
| test_memberships.py | `test_spec_example_member_prices[None-1180.00]` | ✅ Passed |
| test_memberships.py | `test_spec_example_member_prices[5-1121.00]` | ✅ Passed |
| test_memberships.py | `test_spec_example_member_prices[10-1062.00]` | ✅ Passed |
| test_memberships.py | `test_spec_example_member_prices[15-1003.00]` | ✅ Passed |
| test_memberships.py | `test_member_price_gst_inclusive` | ✅ Passed |
| test_memberships.py | `test_prorated_credit` | ✅ Passed |
| test_memberships.py | `test_plan_crud_and_validation` | ✅ Passed |
| test_memberships.py | `test_membership_admin_permissions` | ✅ Passed |
| test_memberships.py | `test_different_plans_and_rule_priority` | ✅ Passed |
| test_memberships.py | `test_rule_validation` | ✅ Passed |
| test_memberships.py | `test_1_customer_without_membership` | ✅ Passed |
| test_memberships.py | `test_2_purchase_then_staff_records_payment` | ✅ Passed |
| test_memberships.py | `test_3_active_member_rules` | ✅ Passed |
| test_memberships.py | `test_4_expired_membership` | ✅ Passed |
| test_memberships.py | `test_5_upgrade_with_prorated_credit` | ✅ Passed |
| test_memberships.py | `test_6_renewal_within_window_starts_after_current` | ✅ Passed |
| test_memberships.py | `test_8_plan_changes_do_not_rewrite_existing_memberships` | ✅ Passed |
| test_memberships.py | `test_10_cancellation_and_refund` | ✅ Passed |
| test_memberships.py | `test_free_plan_activates_immediately` | ✅ Passed |
| test_memberships.py | `test_customer_cancels_own_pending_only` | ✅ Passed |
| test_memberships.py | `test_eligibility_and_availability` | ✅ Passed |
| test_memberships.py | `test_staff_cannot_buy_and_grant_complimentary` | ✅ Passed |
| test_memberships.py | `test_plan_with_members_cannot_be_deleted` | ✅ Passed |
| test_memberships.py | `test_members_list_filters` | ✅ Passed |
| test_memberships.py | `test_popup_modes` | ✅ Passed |
| test_memberships.py | `test_demo_plans_seed_is_idempotent` | ✅ Passed |
| test_notifications.py | `test_welcome_on_registration_and_marketing_opt_in` | ✅ Passed |
| test_notifications.py | `test_html_is_escaped` | ✅ Passed |
| test_notifications.py | `test_retries_backoff_permanent_failures_and_switches` | ✅ Passed |
| test_notifications.py | `test_order_lifecycle_notifications` | ✅ Passed |
| test_notifications.py | `test_rolled_back_orders_send_nothing` | ✅ Passed |
| test_notifications.py | `test_sms_queue_and_providers` | ✅ Passed |
| test_notifications.py | `test_templates_edit_switch_off_and_test_send` | ✅ Passed |
| test_notifications.py | `test_customer_inbox_read_state` | ✅ Passed |
| test_notifications.py | `test_campaigns_audience_and_consent` | ✅ Passed |
| test_notifications.py | `test_membership_activation_expiry_reminders` | ✅ Passed |
| test_orders.py | `test_cart_add_update_remove_and_stock_limits` | ✅ Passed |
| test_orders.py | `test_cart_is_customers_only` | ✅ Passed |
| test_orders.py | `test_guest_cart_merge_caps_at_stock_and_skips_bad_items` | ✅ Passed |
| test_orders.py | `test_cart_voucher_apply_reject_remove` | ✅ Passed |
| test_orders.py | `test_cod_order_snapshot_stock_and_cart` | ✅ Passed |
| test_orders.py | `test_place_order_rechecks_total_stock_and_inputs` | ✅ Passed |
| test_orders.py | `test_pickup_cod_limit_and_disabled_methods` | ✅ Passed |
| test_orders.py | `test_voucher_redeemed_on_order_and_rejected_if_no_longer_valid` | ✅ Passed |
| test_orders.py | `test_last_unit_can_only_be_sold_once` | ✅ Passed |
| test_orders.py | `test_online_payment_reserves_then_confirms_on_verified_payment` | ✅ Passed |
| test_orders.py | `test_forged_or_mismatched_payments_are_never_accepted` | ✅ Passed |
| test_orders.py | `test_failed_payment_then_retry` | ✅ Passed |
| test_orders.py | `test_webhook_signature_dedup_capture_and_failure` | ✅ Passed |
| test_orders.py | `test_unpaid_orders_expire_and_give_back_stock_and_voucher` | ✅ Passed |
| test_orders.py | `test_expiry_job_module` | ✅ Passed |
| test_orders.py | `test_customer_cancel_rules_and_stock_restore` | ✅ Passed |
| test_orders.py | `test_cancelling_paid_online_order_refunds_automatically` | ✅ Passed |
| test_orders.py | `test_staff_fulfilment_flow_cod_collection_and_refunds` | ✅ Passed |
| test_orders.py | `test_pickup_order_can_go_from_packed_to_delivered` | ✅ Passed |
| test_orders.py | `test_lists_filters_and_customer_stats` | ✅ Passed |
| test_orders.py | `test_order_permissions_and_cost_visibility` | ✅ Passed |
| test_orders.py | `test_staff_actions_are_audited` | ✅ Passed |
| test_orders.py | `test_membership_paid_online_activates` | ✅ Passed |
| test_orders.py | `test_razorpay_client_against_mock_api` | ✅ Passed |
| test_orders.py | `test_guest_cart_is_priced_with_pictures_and_links` | ✅ Passed |
| test_orders.py | `test_production_refuses_the_test_gateway` | ✅ Passed |
| test_pricing_engine.py | `test_gst_rates_exclusive[5-100-120-5.00-105.00]` | ✅ Passed |
| test_pricing_engine.py | `test_gst_rates_exclusive[12-250-300-30.00-280.00]` | ✅ Passed |
| test_pricing_engine.py | `test_gst_rates_exclusive[18-1000-1500-180.00-1180.00]` | ✅ Passed |
| test_pricing_engine.py | `test_gst_rates_exclusive[28-100-150-28.00-128.00]` | ✅ Passed |
| test_pricing_engine.py | `test_gst_inclusive_extracts_tax_never_adds_it` | ✅ Passed |
| test_pricing_engine.py | `test_gst_exclusive_quantity` | ✅ Passed |
| test_pricing_engine.py | `test_intra_state_cgst_sgst_never_lose_a_paisa` | ✅ Passed |
| test_pricing_engine.py | `test_inter_state_igst` | ✅ Passed |
| test_pricing_engine.py | `test_percentage_voucher` | ✅ Passed |
| test_pricing_engine.py | `test_fixed_voucher` | ✅ Passed |
| test_pricing_engine.py | `test_voucher_on_gst_inclusive_price` | ✅ Passed |
| test_pricing_engine.py | `test_discount_greater_than_permitted_is_capped[voucher0-1000.00]` | ✅ Passed |
| test_pricing_engine.py | `test_discount_greater_than_permitted_is_capped[voucher1-200.00]` | ✅ Passed |
| test_pricing_engine.py | `test_discount_greater_than_permitted_is_capped[voucher2-1000.00]` | ✅ Passed |
| test_pricing_engine.py | `test_membership_plus_voucher_never_exceed_sale_value` | ✅ Passed |
| test_pricing_engine.py | `test_mrp_protection` | ✅ Passed |
| test_pricing_engine.py | `test_mrp_is_never_modified` | ✅ Passed |
| test_pricing_engine.py | `test_decimal_rounding` | ✅ Passed |
| test_pricing_engine.py | `test_allocate_always_sums_exactly_and_never_exceeds_a_weight` | ✅ Passed |
| test_pricing_engine.py | `test_membership_rules_and_per_order_cap` | ✅ Passed |
| test_pricing_engine.py | `test_combinable_voucher_applies_after_membership` | ✅ Passed |
| test_pricing_engine.py | `test_not_combinable_best_for_customer[150-voucher-1003.00]` | ✅ Passed |
| test_pricing_engine.py | `test_not_combinable_best_for_customer[50-membership-1062.00]` | ✅ Passed |
| test_pricing_engine.py | `test_store_setting_forbids_stacking_and_other_strategies` | ✅ Passed |
| test_pricing_engine.py | `test_voucher_product_and_category_restrictions` | ✅ Passed |
| test_pricing_engine.py | `test_minimum_purchase_counts_payable_value_after_membership` | ✅ Passed |
| test_pricing_engine.py | `test_shipping_charge_free_above_and_gst` | ✅ Passed |
| test_pricing_engine.py | `test_free_shipping_voucher` | ✅ Passed |
| test_pricing_engine.py | `test_empty_and_invalid_input` | ✅ Passed |
| test_pricing_gst.py | `test_exclusive_pricing_adds_gst_once[5-50.00-1050.00]` | ✅ Passed |
| test_pricing_gst.py | `test_exclusive_pricing_adds_gst_once[12-120.00-1120.00]` | ✅ Passed |
| test_pricing_gst.py | `test_exclusive_pricing_adds_gst_once[18-180.00-1180.00]` | ✅ Passed |
| test_pricing_gst.py | `test_exclusive_pricing_adds_gst_once[28-280.00-1280.00]` | ✅ Passed |
| test_pricing_gst.py | `test_exclusive_pricing_adds_gst_once[40-400.00-1400.00]` | ✅ Passed |
| test_pricing_gst.py | `test_exclusive_pricing_adds_gst_once[0-0.00-1000.00]` | ✅ Passed |
| test_pricing_gst.py | `test_inclusive_pricing_extracts_gst_without_adding_it[5-952.38-47.62]` | ✅ Passed |
| test_pricing_gst.py | `test_inclusive_pricing_extracts_gst_without_adding_it[12-892.86-107.14]` | ✅ Passed |
| test_pricing_gst.py | `test_inclusive_pricing_extracts_gst_without_adding_it[18-847.46-152.54]` | ✅ Passed |
| test_pricing_gst.py | `test_inclusive_pricing_extracts_gst_without_adding_it[28-781.25-218.75]` | ✅ Passed |
| test_pricing_gst.py | `test_inclusive_pricing_extracts_gst_without_adding_it[40-714.29-285.71]` | ✅ Passed |
| test_pricing_gst.py | `test_intra_state_split_never_loses_a_paisa` | ✅ Passed |
| test_pricing_gst.py | `test_rounding_is_half_up` | ✅ Passed |
| test_pricing_gst.py | `test_split_inclusive_sums_exactly_for_awkward_values` | ✅ Passed |
| test_pricing_gst.py | `test_mrp_protection_flag` | ✅ Passed |
| test_pricing_gst.py | `test_saving_vs_mrp` | ✅ Passed |
| test_pricing_gst.py | `test_margin_uses_taxable_value` | ✅ Passed |
| test_pricing_gst.py | `test_breakdown_serialises_money_as_strings` | ✅ Passed |
| test_product_images.py | `test_upload_multiple_converts_to_webp_with_thumbnails` | ✅ Passed |
| test_product_images.py | `test_exif_and_gps_metadata_is_stripped` | ✅ Passed |
| test_product_images.py | `test_primary_reorder_alt_and_delete` | ✅ Passed |
| test_product_images.py | `test_image_attached_to_variant` | ✅ Passed |
| test_product_images.py | `test_rejects_bad_images_and_keeps_nothing[svg-with-script]` | ✅ Passed |
| test_product_images.py | `test_rejects_bad_images_and_keeps_nothing[gif-header-only]` | ✅ Passed |
| test_product_images.py | `test_rejects_bad_images_and_keeps_nothing[png-broken-body]` | ✅ Passed |
| test_product_images.py | `test_rejects_bad_images_and_keeps_nothing[png-too-small]` | ✅ Passed |
| test_product_images.py | `test_rejects_bad_images_and_keeps_nothing[real-tiff]` | ✅ Passed |
| test_product_images.py | `test_rejects_bad_images_and_keeps_nothing[real-bmp]` | ✅ Passed |
| test_product_images.py | `test_rejects_bad_images_and_keeps_nothing[real-gif]` | ✅ Passed |
| test_product_images.py | `test_image_count_limit` | ✅ Passed |
| test_product_images.py | `test_image_endpoints_need_products_permission` | ✅ Passed |
| test_product_images.py | `test_brand_logo_upload` | ✅ Passed |
| test_product_images.py | `test_only_png_jpeg_webp_decoders_ever_touch_uploads` | ✅ Passed |
| test_products.py | `test_create_simple_product_with_opening_stock` | ✅ Passed |
| test_products.py | `test_create_with_variants` | ✅ Passed |
| test_products.py | `test_variant_rules[variants0-at least one attribute]` | ✅ Passed |
| test_products.py | `test_variant_rules[variants1-same attributes]` | ✅ Passed |
| test_products.py | `test_variant_rules[variants2-different SKU]` | ✅ Passed |
| test_products.py | `test_create_validation[over0-hsn_code]` | ✅ Passed |
| test_products.py | `test_create_validation[over1-gst_rate]` | ✅ Passed |
| test_products.py | `test_create_validation[over2-unit]` | ✅ Passed |
| test_products.py | `test_create_validation[over3-name]` | ✅ Passed |
| test_products.py | `test_create_validation[over4-category_id]` | ✅ Passed |
| test_products.py | `test_create_validation[over5-brand_id]` | ✅ Passed |
| test_products.py | `test_create_validation[over6-variants.0]` | ✅ Passed |
| test_products.py | `test_create_validation[over7-variants.0.sale_value]` | ✅ Passed |
| test_products.py | `test_create_validation[over8-variants.0.sale_value]` | ✅ Passed |
| test_products.py | `test_create_validation[over9-variants.0.sale_value]` | ✅ Passed |
| test_products.py | `test_create_validation[over10-variants.0.mrp]` | ✅ Passed |
| test_products.py | `test_create_validation[over11-variants.0.opening_stock]` | ✅ Passed |
| test_products.py | `test_create_validation[over12-weight_grams]` | ✅ Passed |
| test_products.py | `test_create_validation[over13-variants.0.purchase_cost]` | ✅ Passed |
| test_products.py | `test_create_validation[over14-variants.0.sku]` | ✅ Passed |
| test_products.py | `test_create_validation[over15-variants.0.barcode]` | ✅ Passed |
| test_products.py | `test_create_validation[over16-variants.0.opening_stock]` | ✅ Passed |
| test_products.py | `test_create_validation[over17-variants.0.opening_stock]` | ✅ Passed |
| test_products.py | `test_create_validation[over18-variants]` | ✅ Passed |
| test_products.py | `test_subcategory_must_belong_to_category` | ✅ Passed |
| test_products.py | `test_fractional_stock_for_weighed_units` | ✅ Passed |
| test_products.py | `test_unique_sku_barcode_and_code` | ✅ Passed |
| test_products.py | `test_mrp_ceiling_for_gst_exclusive_prices` | ✅ Passed |
| test_products.py | `test_changing_gst_rate_rechecks_mrp` | ✅ Passed |
| test_products.py | `test_default_price_mode_from_settings` | ✅ Passed |
| test_products.py | `test_activation_needs_an_active_priced_variant` | ✅ Passed |
| test_products.py | `test_purchase_cost_hidden_without_permission` | ✅ Passed |
| test_products.py | `test_price_change_creates_history_and_audit` | ✅ Passed |
| test_products.py | `test_mrp_is_never_overwritten_by_sale_changes` | ✅ Passed |
| test_products.py | `test_db_rejects_sale_above_mrp_even_if_app_checks_are_bypassed` | ✅ Passed |
| test_products.py | `test_update_product_fields` | ✅ Passed |
| test_products.py | `test_variant_lifecycle` | ✅ Passed |
| test_products.py | `test_delete_product_is_soft_and_keeps_skus_reserved` | ✅ Passed |
| test_products.py | `test_list_search_filters_and_sort` | ✅ Passed |
| test_products.py | `test_price_preview` | ✅ Passed |
| test_products.py | `test_product_permissions` | ✅ Passed |
| test_products.py | `test_price_preview_rejects_garbage_with_422[body0]` | ✅ Passed |
| test_products.py | `test_price_preview_rejects_garbage_with_422[body1]` | ✅ Passed |
| test_products.py | `test_price_preview_rejects_garbage_with_422[body2]` | ✅ Passed |
| test_products.py | `test_price_preview_rejects_garbage_with_422[body3]` | ✅ Passed |
| test_products.py | `test_price_preview_rejects_garbage_with_422[body4]` | ✅ Passed |
| test_purchasing.py | `test_financial_year[d0-2026-27]` | ✅ Passed |
| test_purchasing.py | `test_financial_year[d1-2025-26]` | ✅ Passed |
| test_purchasing.py | `test_financial_year[d2-2026-27]` | ✅ Passed |
| test_purchasing.py | `test_financial_year[d3-2099-00]` | ✅ Passed |
| test_purchasing.py | `test_supplier_crud_and_validation` | ✅ Passed |
| test_purchasing.py | `test_supplier_delete_rules` | ✅ Passed |
| test_purchasing.py | `test_po_totals_intra_state` | ✅ Passed |
| test_purchasing.py | `test_po_totals_inter_state_and_preview` | ✅ Passed |
| test_purchasing.py | `test_po_validation[<lambda>-None]` | ✅ Passed |
| test_purchasing.py | `test_po_validation[<lambda>-items.0.discount]` | ✅ Passed |
| test_purchasing.py | `test_po_validation[<lambda>-items.0.quantity0]` | ✅ Passed |
| test_purchasing.py | `test_po_validation[<lambda>-items.0.quantity1]` | ✅ Passed |
| test_purchasing.py | `test_po_validation[<lambda>-items.0.variant_id]` | ✅ Passed |
| test_purchasing.py | `test_po_validation[<lambda>-items.0.gst_rate]` | ✅ Passed |
| test_purchasing.py | `test_po_validation[<lambda>-items.0.unit_cost]` | ✅ Passed |
| test_purchasing.py | `test_po_lifecycle_rules` | ✅ Passed |
| test_purchasing.py | `test_inactive_supplier_blocked` | ✅ Passed |
| test_purchasing.py | `test_draft_receipt_changes_nothing_confirm_adds_stock` | ✅ Passed |
| test_purchasing.py | `test_receipt_updates_product_purchase_cost_with_history` | ✅ Passed |
| test_purchasing.py | `test_receipt_can_skip_cost_update` | ✅ Passed |
| test_purchasing.py | `test_cannot_over_receive_and_stale_drafts_are_rechecked` | ✅ Passed |
| test_purchasing.py | `test_full_receipt_completes_order` | ✅ Passed |
| test_purchasing.py | `test_close_partially_received` | ✅ Passed |
| test_purchasing.py | `test_payments_against_received_value` | ✅ Passed |
| test_purchasing.py | `test_purchase_return_reduces_stock_and_payable` | ✅ Passed |
| test_purchasing.py | `test_return_is_atomic_when_stock_is_short` | ✅ Passed |
| test_purchasing.py | `test_cancel_discards_draft_receipts` | ✅ Passed |
| test_purchasing.py | `test_po_list_filters` | ✅ Passed |
| test_purchasing.py | `test_purchasing_permissions` | ✅ Passed |
| test_purchasing.py | `test_concurrent_numbering_is_gap_free_and_unique` | ✅ Passed |
| test_purchasing.py | `test_audit_trail` | ✅ Passed |
| test_query_counts.py | `test_query_counts_do_not_grow_with_data` | ✅ Passed |
| test_rbac.py | `test_customer_blocked_from_admin_apis` | ✅ Passed |
| test_rbac.py | `test_anonymous_blocked_from_admin_apis` | ✅ Passed |
| test_rbac.py | `test_admin_has_staff_access_but_not_superadmin_permissions` | ✅ Passed |
| test_rbac.py | `test_superadmin_lists_roles_and_permissions` | ✅ Passed |
| test_rbac.py | `test_superadmin_grants_and_revokes_admin_permission_live` | ✅ Passed |
| test_rbac.py | `test_role_permission_guards` | ✅ Passed |
| test_rbac.py | `test_staff_cannot_use_customer_only_endpoints` | ✅ Passed |
| test_rbac.py | `test_deactivated_admin_token_stops_working` | ✅ Passed |
| test_reports.py | `test_sales_report_by_day_month_year` | ✅ Passed |
| test_reports.py | `test_product_category_customer_reports_are_net_of_returns` | ✅ Passed |
| test_reports.py | `test_gst_report_nets_credit_notes_and_adds_purchases_and_memberships` | ✅ Passed |
| test_reports.py | `test_profit_and_loss_and_inventory` | ✅ Passed |
| test_reports.py | `test_voucher_usage_report` | ✅ Passed |
| test_reports.py | `test_exports_csv_excel_pdf` | ✅ Passed |
| test_reports.py | `test_dashboard_tiles_and_charts` | ✅ Passed |
| test_reports.py | `test_permissions_hide_purchase_value_and_profit` | ✅ Passed |
| test_reports.py | `test_report_input_validation` | ✅ Passed |
| test_reports.py | `test_sales_without_a_recorded_cost_are_flagged` | ✅ Passed |
| test_reports.py | `test_category_report_with_several_categories` | ✅ Passed |
| test_reports.py | `test_gst_report_splits_b2b_and_b2c` | ✅ Passed |
| test_rollback.py | `test_failed_order_leaves_no_trace` | ✅ Passed |
| test_rollback.py | `test_failed_goods_receipt_adds_no_stock` | ✅ Passed |
| test_rollback.py | `test_failed_membership_activation_leaves_it_pending` | ✅ Passed |
| test_rollback.py | `test_gateway_refusal_changes_nothing` | ✅ Passed |
| test_rollback.py | `test_failed_cancellation_keeps_stock_and_order` | ✅ Passed |
| test_route_gaps.py | `test_banner_update_and_validation` | ✅ Passed |
| test_route_gaps.py | `test_category_image_and_public_category_tree` | ✅ Passed |
| test_route_gaps.py | `test_plan_detail` | ✅ Passed |
| test_route_gaps.py | `test_clear_attention` | ✅ Passed |
| test_route_gaps.py | `test_admin_return_detail_and_partners_list_update` | ✅ Passed |
| test_route_gaps.py | `test_dispatch_now` | ✅ Passed |
| test_security.py | `test_route_lists_are_not_empty` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/auth/logout-all]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/auth/me]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/auth/change-password]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/account/addresses]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/account/addresses]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/account/addresses/{address_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PATCH /api/v1/account/addresses/{address_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/account/addresses/{address_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/account/addresses/{address_id}/default]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/roles]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/permissions]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/roles/{role_id}/permissions]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/ping]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/staff]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/staff]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/staff/{user_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PATCH /api/v1/admin/staff/{user_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/staff/{user_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/staff/{user_id}/reset-password]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/customers]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/customers/{user_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PATCH /api/v1/admin/customers/{user_id}/status]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/settings]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/settings/{group}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/settings/company/logo]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/settings/company/logo]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/audit-logs]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/audit-logs/actions]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/categories]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/categories]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PATCH /api/v1/admin/categories/{category_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/categories/{category_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/categories/{category_id}/image]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/brands/options]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/brands]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/brands]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PATCH /api/v1/admin/brands/{brand_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/brands/{brand_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/brands/{brand_id}/logo]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/catalog/options]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/products]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/products]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/products/price-preview]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/products/{product_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PATCH /api/v1/admin/products/{product_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/products/{product_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PATCH /api/v1/admin/products/{product_id}/status]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/products/{product_id}/variants]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PATCH /api/v1/admin/products/{product_id}/variants/{variant_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/products/{product_id}/variants/{variant_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/products/{product_id}/price-history]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/products/{product_id}/images]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PATCH /api/v1/admin/products/{product_id}/images/{image_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/products/{product_id}/images/{image_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/products/{product_id}/images/order]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/suppliers]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/suppliers]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/suppliers/{supplier_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PATCH /api/v1/admin/suppliers/{supplier_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/suppliers/{supplier_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/purchase-orders]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/purchase-orders]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/purchase-orders/preview]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/purchase-orders/{po_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/purchase-orders/{po_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/purchase-orders/{po_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/purchase-orders/{po_id}/place]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/purchase-orders/{po_id}/cancel]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/purchase-orders/{po_id}/close]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/purchase-orders/{po_id}/receipts]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/purchase-orders/{po_id}/receipts/{receipt_id}/confirm]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/purchase-orders/{po_id}/receipts/{receipt_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/purchase-orders/{po_id}/returns]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/supplier-payments]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/supplier-payments]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/inventory]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/inventory/summary]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/inventory/variants/search]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/inventory/adjustments]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/inventory/ledger]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/memberships/plans]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/memberships/plans]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/memberships/plans/{plan_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PATCH /api/v1/admin/memberships/plans/{plan_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/memberships/plans/{plan_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/memberships/plans/{plan_id}/category-rules]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/memberships/plans/{plan_id}/product-rules]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/memberships/plans/{plan_id}/{kind}-rules/{rule_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/memberships/product-prices/{product_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/memberships/members]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/memberships/members/{membership_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/memberships/members/{membership_id}/activate]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/memberships/members/{membership_id}/cancel]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/memberships/members/grant]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/memberships/me]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/memberships/popup]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/memberships/purchase]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/memberships/me/{membership_id}/cancel]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/coupons]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/coupons]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/coupons/{coupon_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/coupons/{coupon_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/coupons/{coupon_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/pricing/quote]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/coupons/mine]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/account/wishlist]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/account/wishlist/{slug}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/account/wishlist/{product_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/account/recently-viewed]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/account/recently-viewed]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/account/recently-viewed/{slug}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/banners]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/banners]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/banners/{banner_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/banners/{banner_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/banners/{banner_id}/image]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/pages]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/pages/{slug}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/pages/{slug}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/reviews]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/reviews/{review_id}/moderate]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/cart]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/cart/items]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/cart/items/{variant_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/cart/merge]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/cart/coupon]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/cart/coupon]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/checkout/options]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/orders]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/orders]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/orders/stats]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/orders/{order_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/orders/{order_id}/cancel]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/orders/{order_id}/pay]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/payments]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/payments/membership/{membership_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/payments/verify]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/payments/failed]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/orders]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/orders/summary]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/orders/{order_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/orders/{order_id}/status]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/orders/{order_id}/cancel]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/orders/{order_id}/refund]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/orders/{order_id}/clear-attention]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/payments]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/account/invoices]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/account/invoices/{doc_id}/pdf]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/orders/{order_id}/returnable]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/orders/{order_id}/returns]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/account/returns]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/account/returns/{return_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/account/returns/{return_id}/cancel]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/orders/{order_id}/ship]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/orders/{order_id}/shipment-events]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/orders/{order_id}/invoice]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/invoices]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/invoices/{doc_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/invoices/{doc_id}/pdf]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/returns]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/returns/{return_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/returns/{return_id}/approve]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/returns/{return_id}/reject]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/returns/{return_id}/receive]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/returns/{return_id}/refund]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/shipping/methods]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/shipping/methods]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/shipping/methods/{method_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/shipping/methods/{method_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/shipping/pincodes]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/shipping/pincodes]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/shipping/pincodes/{pin_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/shipping/partners]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/shipping/partners]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/shipping/partners/{partner_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[DELETE /api/v1/admin/shipping/partners/{partner_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/shipping/shipments]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/shipping/report]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/account/notifications]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/account/notifications/unread-count]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/account/notifications/{notification_id}/read]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/account/notifications/read-all]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/account/preferences]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/account/preferences]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/notifications/templates]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[PUT /api/v1/admin/notifications/templates/{template_id}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/notifications/templates/{template_id}/test]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/notifications/outbox]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/notifications/outbox/{outbox_id}/retry]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/notifications/dispatch]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/notifications/campaigns]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[POST /api/v1/admin/notifications/campaigns]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/notifications/campaigns/audience]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/dashboard]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/reports]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/reports/{key}]` | ✅ Passed |
| test_security.py | `test_anonymous_gets_401[GET /api/v1/admin/reports/{key}/export]` | ✅ Passed |
| test_security.py | `test_every_admin_route_refuses_customers_and_permissionless_staff` | ✅ Passed |
| test_security.py | `test_customer_only_routes_refuse_staff` | ✅ Passed |
| test_security.py | `test_customers_cannot_touch_each_others_data` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/store/products-None]` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/store/search/suggest-None]` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/admin/orders-admin]` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/admin/customers-admin]` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/admin/products-admin]` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/admin/suppliers-admin]` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/admin/audit-logs-admin]` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/admin/invoices-admin]` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/admin/notifications/outbox-admin]` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/admin/coupons-admin]` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/admin/inventory-admin]` | ✅ Passed |
| test_security.py | `test_hostile_search_text_is_harmless[/admin/staff-admin]` | ✅ Passed |
| test_security.py | `test_like_wildcards_are_literal` | ✅ Passed |
| test_security.py | `test_mass_assignment_is_ignored` | ✅ Passed |
| test_security.py | `test_markup_in_names_is_stored_as_text_and_pdfs_still_render` | ✅ Passed |
| test_security.py | `test_spreadsheet_formulas_in_names_are_neutralised` | ✅ Passed |
| test_security.py | `test_security_headers_and_no_server_details` | ✅ Passed |
| test_security.py | `test_unexpected_errors_return_a_clean_json_500` | ✅ Passed |
| test_settings.py | `test_superadmin_reads_grouped_settings_with_metadata` | ✅ Passed |
| test_settings.py | `test_settings_require_settings_permission` | ✅ Passed |
| test_settings.py | `test_update_company_normalises_and_audits` | ✅ Passed |
| test_settings.py | `test_company_validation[body0-gstin]` | ✅ Passed |
| test_settings.py | `test_company_validation[body1-gstin]` | ✅ Passed |
| test_settings.py | `test_company_validation[body2-gstin]` | ✅ Passed |
| test_settings.py | `test_company_validation[body3-state_code]` | ✅ Passed |
| test_settings.py | `test_company_validation[body4-pan]` | ✅ Passed |
| test_settings.py | `test_company_validation[body5-email]` | ✅ Passed |
| test_settings.py | `test_company_validation[body6-pincode]` | ✅ Passed |
| test_settings.py | `test_company_validation[body7-name]` | ✅ Passed |
| test_settings.py | `test_company_validation[body8-name]` | ✅ Passed |
| test_settings.py | `test_company_validation[body9-not_a_setting]` | ✅ Passed |
| test_settings.py | `test_gstin_and_state_change_together` | ✅ Passed |
| test_settings.py | `test_pan_must_match_gstin` | ✅ Passed |
| test_settings.py | `test_invalid_group_update_changes_nothing` | ✅ Passed |
| test_settings.py | `test_typed_validation[tax-body0-True]` | ✅ Passed |
| test_settings.py | `test_typed_validation[tax-body1-False]` | ✅ Passed |
| test_settings.py | `test_typed_validation[tax-body2-True]` | ✅ Passed |
| test_settings.py | `test_typed_validation[tax-body3-False]` | ✅ Passed |
| test_settings.py | `test_typed_validation[tax-body4-False]` | ✅ Passed |
| test_settings.py | `test_typed_validation[tax-body5-False]` | ✅ Passed |
| test_settings.py | `test_typed_validation[membership_popup-body6-True]` | ✅ Passed |
| test_settings.py | `test_typed_validation[membership_popup-body7-False]` | ✅ Passed |
| test_settings.py | `test_typed_validation[membership_popup-body8-False]` | ✅ Passed |
| test_settings.py | `test_typed_validation[pricing-body9-True]` | ✅ Passed |
| test_settings.py | `test_typed_validation[invoice-body10-False]` | ✅ Passed |
| test_settings.py | `test_decimal_stored_with_two_places` | ✅ Passed |
| test_settings.py | `test_unknown_group_404` | ✅ Passed |
| test_settings.py | `test_registration_settings_take_effect` | ✅ Passed |
| test_settings.py | `test_public_endpoint_only_exposes_public_keys` | ✅ Passed |
| test_settings.py | `test_logo_upload_replace_and_remove` | ✅ Passed |
| test_settings.py | `test_logo_rejects_non_images[<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>-logo.svg-image/svg+xml]` | ✅ Passed |
| test_settings.py | `test_logo_rejects_non_images[<?php echo 'x'; ?>-logo.png-image/png]` | ✅ Passed |
| test_settings.py | `test_logo_rejects_non_images[GIF89a\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-logo.gif-image/gif]` | ✅ Passed |
| test_settings.py | `test_logo_rejects_non_images[MZ\x90\x00-logo.jpg-image/jpeg]` | ✅ Passed |
| test_settings.py | `test_logo_size_limit` | ✅ Passed |
| test_settings.py | `test_logo_upload_requires_permission` | ✅ Passed |
| test_settings.py | `test_logo_key_cannot_be_set_directly` | ✅ Passed |
| test_smtp.py | `test_sends_multipart_email_over_starttls_with_login` | ✅ Passed |
| test_smtp.py | `test_implicit_tls_skips_starttls` | ✅ Passed |
| test_smtp.py | `test_refused_address_is_permanent_other_errors_retry` | ✅ Passed |
| test_smtp.py | `test_header_injection_is_refused_not_sent` | ✅ Passed |
| test_smtp.py | `test_customer_names_cannot_inject_headers` | ✅ Passed |
| test_spec_scenarios.py | `test_12_and_28_percent_gst_once_allowed` | ✅ Passed |
| test_spec_scenarios.py | `test_membership_discount_change_after_an_order_never_touches_it` | ✅ Passed |
| test_spec_scenarios.py | `test_stock_ledger_always_adds_up` | ✅ Passed |
| test_staff.py | `test_superadmin_creates_admin_who_can_log_in` | ✅ Passed |
| test_staff.py | `test_create_validation_and_duplicates` | ✅ Passed |
| test_staff.py | `test_admin_without_permission_is_forbidden` | ✅ Passed |
| test_staff.py | `test_list_search_filter_sort_and_paginate` | ✅ Passed |
| test_staff.py | `test_customers_never_appear_in_staff_list` | ✅ Passed |
| test_staff.py | `test_deactivate_and_role_change_revoke_sessions` | ✅ Passed |
| test_staff.py | `test_cannot_lock_yourself_out` | ✅ Passed |
| test_staff.py | `test_super_admin_can_be_deactivated_only_while_another_remains` | ✅ Passed |
| test_staff.py | `test_delegated_admin_cannot_manage_super_admins` | ✅ Passed |
| test_staff.py | `test_reset_password_signs_user_out` | ✅ Passed |
| test_staff.py | `test_delete_is_soft_and_frees_email` | ✅ Passed |
| test_staff.py | `test_create_requires_fields[full_name]` | ✅ Passed |
| test_staff.py | `test_create_requires_fields[email]` | ✅ Passed |
| test_staff.py | `test_create_requires_fields[password]` | ✅ Passed |
| test_staff.py | `test_register_customer_not_affected` | ✅ Passed |
| test_staff.py | `test_password_for_staff_never_returned` | ✅ Passed |
| test_storefront.py | `test_listing_shows_only_sellable_products_with_server_prices` | ✅ Passed |
| test_storefront.py | `test_hide_out_of_stock_setting` | ✅ Passed |
| test_storefront.py | `test_search` | ✅ Passed |
| test_storefront.py | `test_filters_and_facets` | ✅ Passed |
| test_storefront.py | `test_sorting_and_pagination` | ✅ Passed |
| test_storefront.py | `test_member_prices_on_cards` | ✅ Passed |
| test_storefront.py | `test_product_detail` | ✅ Passed |
| test_storefront.py | `test_cards_and_compare` | ✅ Passed |
| test_storefront.py | `test_reviews_moderation_and_rating` | ✅ Passed |
| test_storefront.py | `test_review_settings` | ✅ Passed |
| test_storefront.py | `test_wishlist` | ✅ Passed |
| test_storefront.py | `test_recently_viewed` | ✅ Passed |
| test_storefront.py | `test_banners` | ✅ Passed |
| test_storefront.py | `test_pages` | ✅ Passed |
| test_storefront.py | `test_home` | ✅ Passed |
| test_storefront.py | `test_content_permission` | ✅ Passed |
| test_system.py | `test_health_checks_database` | ✅ Passed |
| test_system.py | `test_security_headers_present` | ✅ Passed |
| test_system.py | `test_openapi_documents_phase1_routes` | ✅ Passed |
| test_system.py | `test_public_settings_hide_private_values` | ✅ Passed |
| test_system.py | `test_cors_allows_frontend_origin_with_credentials` | ✅ Passed |
| test_system.py | `test_cors_rejects_unknown_origin` | ✅ Passed |
| test_system.py | `test_migration_at_head_and_schema_complete` | ✅ Passed |
| test_system.py | `test_seed_is_idempotent` | ✅ Passed |
| test_system.py | `test_cors_exposes_download_file_name` | ✅ Passed |
| test_worker.py | `test_each_job_runs_on_its_own_schedule_and_failures_are_isolated` | ✅ Passed |
| test_worker.py | `test_once_runs_the_real_jobs_against_the_database` | ✅ Passed |
| test_worker.py | `test_sigterm_stops_the_loop_cleanly` | ✅ Passed |

## Frontend end-to-end cases (47)

| Project | Spec | Scenario | Result |
|---|---|---|---|
| desktop | admin-phase2.spec.mjs | Phase 2 · Admin management › staff lifecycle: add → search → edit → reset password → deactivate → reactivate → remove | ✅ Passed |
| desktop | admin-phase2.spec.mjs | Phase 2 · Admin management › customer management: search, detail, deactivate with reason (signs them out), reactivate | ✅ Passed |
| desktop | admin-phase2.spec.mjs | Phase 2 · Admin management › settings: validation, GSTIN, logo upload, toggles, and registration rules take effect | ✅ Passed |
| desktop | admin-phase2.spec.mjs | Phase 2 · Admin management › an Admin only sees the sections their permissions allow | ✅ Passed |
| desktop | admin.spec.mjs | Admin & Super Admin › super admin edits admin role permissions and the admin sees the change | ✅ Passed |
| desktop | admin.spec.mjs | Admin & Super Admin › admin cannot see or open role management and is sent away from customer area | ✅ Passed |
| desktop | admin.spec.mjs | Admin & Super Admin › wrong password shows an error toast | ✅ Passed |
| desktop | catalog.spec.mjs | Phase 3 · Catalogue › create a product with live server-side pricing, images, price change history | ✅ Passed |
| desktop | catalog.spec.mjs | Phase 3 · Catalogue › product with variants: create, add, edit price, delete | ✅ Passed |
| desktop | catalog.spec.mjs | Phase 3 · Catalogue › an Admin without cost permission never sees purchase cost or margin | ✅ Passed |
| desktop | checkout.spec.mjs | Phase 8 · Cart, checkout, payments & orders › payment gateway unreachable at checkout → customer lands on the saved order and can pay from there | ✅ Passed |
| desktop | checkout.spec.mjs | Phase 8 · Cart, checkout, payments & orders › guest cart → sign up (cart merged) → online checkout → failed payment → pay again → tracked order | ✅ Passed |
| desktop | checkout.spec.mjs | Phase 8 · Cart, checkout, payments & orders › voucher + COD pickup → staff fulfils, refunds part → customer sees it; customer cancels another order | ✅ Passed |
| desktop | crawl.spec.mjs | every admin page works (desktop) | ✅ Passed |
| desktop | crawl.spec.mjs | every customer and store page works signed in (desktop) | ✅ Passed |
| desktop | crawl.spec.mjs | every store page works for guests (desktop) | ✅ Passed |
| desktop | crawl.spec.mjs | every admin page works (phone) | ✅ Passed |
| desktop | crawl.spec.mjs | every customer and store page works signed in (phone) | ✅ Passed |
| desktop | crawl.spec.mjs | every store page works for guests (phone) | ✅ Passed |
| desktop | customer.spec.mjs | Customer account › register → session survives reload → addresses → password change → sign in again | ✅ Passed |
| desktop | customer.spec.mjs | Customer account › register form validation and duplicate email | ✅ Passed |
| desktop | customer.spec.mjs | Customer account › route guards: anonymous and customer users are kept out of protected areas | ✅ Passed |
| desktop | fulfilment.spec.mjs | Phase 9 · Shipping, invoices & returns › staff ship with a delivery partner → invoice PDF → delivered → customer returns one → staff refund with credit note | ✅ Passed |
| desktop | fulfilment.spec.mjs | Phase 9 · Shipping, invoices & returns › delivery methods and PIN codes at checkout and on the product page | ✅ Passed |
| desktop | journey.spec.mjs | spec end-to-end: product → plan → register → login → popup → membership → cart → member discount → voucher → GST → payment → order → stock → invoice → admin order → reports | ✅ Passed |
| desktop | membership.spec.mjs | Phase 5 · Memberships › plans & rules → member prices → popup → request → counter payment → upgrade → cancel with refund | ✅ Passed |
| desktop | purchasing.spec.mjs | Phase 4 · Purchasing & inventory › supplier → PO with IGST → receive (draft, confirm) → pay → return → close → adjust → ledger | ✅ Passed |
| desktop | purchasing.spec.mjs | Phase 4 · Purchasing & inventory › Admin without cost permission sees stock levels but no valuation | ✅ Passed |
| desktop | reports-notifications.spec.mjs | Phase 10 · Notifications, reports & dashboard › customer: opts in at sign-up → welcome + order notifications → bell count → mark read → change preferences | ✅ Passed |
| desktop | reports-notifications.spec.mjs | Phase 10 · Notifications, reports & dashboard › staff: edit a message template, send an offer that reaches the customer, delivery log | ✅ Passed |
| desktop | reports-notifications.spec.mjs | Phase 10 · Notifications, reports & dashboard › staff: dashboard stats and charts, sales & GST reports, exports; admin without profit access can't see P&L | ✅ Passed |
| desktop | states.spec.mjs | loading skeletons while the API is slow, then the data | ✅ Passed |
| desktop | states.spec.mjs | a server error shows a clear message with Try again, which recovers | ✅ Passed |
| desktop | states.spec.mjs | no connection: the shop says so instead of showing an empty page | ✅ Passed |
| desktop | states.spec.mjs | validation errors from the server appear next to the right field | ✅ Passed |
| desktop | states.spec.mjs | dialogs: Escape and Cancel close without doing anything | ✅ Passed |
| desktop | states.spec.mjs | pages that don't exist | ✅ Passed |
| desktop | states.spec.mjs | a session ended elsewhere sends the customer back to sign in | ✅ Passed |
| desktop | states.spec.mjs | guests are sent to sign in from private pages and come back after | ✅ Passed |
| desktop | storefront.spec.mjs | Phase 7 · Storefront › search → filters & sorting → product details → wishlist, compare, review → moderation | ✅ Passed |
| desktop | storefront.spec.mjs | Phase 7 · Storefront › staff manage homepage banners and website pages | ✅ Passed |
| desktop | vouchers.spec.mjs | Phase 6 · Vouchers & price engine › voucher admin → price calculator (guest, member, voucher, stacking, IGST) → My coupons | ✅ Passed |
| desktop | vouchers.spec.mjs | Phase 6 · Vouchers & price engine › an Admin with product rights only gets the calculator, not voucher management | ✅ Passed |
| mobile | mobile.spec.mjs | mobile: auth pages and dashboard menu work on a phone viewport | ✅ Passed |
| mobile | mobile.spec.mjs | mobile: shopping on a phone — category menu, search, filters dialog, no sideways scroll | ✅ Passed |
| mobile | mobile.spec.mjs | mobile: add to cart, cart and checkout fit a phone screen | ✅ Passed |
| mobile | mobile.spec.mjs | mobile: order tracking, invoice and returns fit a phone screen | ✅ Passed |

## Not tested, and limits of this run
- **Docker images were not built here.** This sandbox's network blocks every container registry, so no base image (python, node, mysql, nginx) could be pulled. The compose file and Dockerfiles were validated (`docker compose config`), and the same stack was rehearsed without containers: the lock-only venv, the entrypoint, the pruned web build, the real nginx template, TLS, production settings, the smoke test and the backup/restore drill. **On the server, run `docker compose up -d --build` once, then the smoke test (DEPLOYMENT.md §1).**
- **nginx version:** the rehearsal used nginx 1.24 (`listen 443 ssl http2`). The compose image is 1.27 (`http2 on;`) and has not been run here.
- **Live Razorpay:** not tested against Razorpay's real servers (no keys or network access here). The production client is tested against a mock of Razorpay's API, and browser payments use the built-in test gateway with the same server-side checks. **Before go-live, run one real test-mode payment, refund and webhook with your Razorpay test keys.**
- **Courier integrations:** delivery partners are recorded by hand (partner, tracking number, updates); no courier API is connected, so automatic tracking updates aren't tested. The tracking link opens the partner's own page.
- **Invoice PDFs** were checked by rendering them to images and reading them, not by a GST filing tool or your CA. Please have your CA review one invoice and one credit note (layout, fields, SAC/HSN for the delivery charge).
- **What "tested" means here:** every page, route and spec scenario has an automated test; that is not proof of no bugs. A short manual pass on a real phone and a CA review of one month's GST report are still worth doing before launch.
- **Email and SMS providers:** not sent through real SMTP, MSG91 or Twilio (no accounts or network here). Tested with the console and in-memory providers and with mocked MSG91/Twilio HTTP calls. **After adding your keys, use “send test” on one email and one SMS template, and check that the SMS text matches the DLT-registered template exactly.**
- **Reports** were checked against hand-calculated figures in tests and against the demo store in screenshots. Have your CA reconcile the GST report with your GSTR-1/3B for one month before relying on it.

## How to reproduce
```bash
cd backend && pytest -v                 # needs MySQL with the ecom_test database
cd frontend && npm run test:e2e         # builds, starts API + web, runs Playwright (PW_CHROME_PATH=/path/to/chrome optional)
```
Note: the E2E suite runs against the development database (`ecom`) and leaves its uniquely-named test accounts behind. Membership plans it creates (codes `E2E_…`) are made inactive afterwards, and again by the E2E global setup, so the membership popup never interferes with other specs.
