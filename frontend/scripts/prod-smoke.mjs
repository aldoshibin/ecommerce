#!/usr/bin/env node
/**
 * Post-deploy smoke test, run against the public URL (through nginx/TLS), with a real browser.
 *
 *   SMOKE_URL=https://shop.example.com SMOKE_ADMIN_EMAIL=… SMOKE_ADMIN_PASSWORD=… node scripts/prod-smoke.mjs
 *   … node scripts/prod-smoke.mjs --write      # staging/rehearsal only: also places a real (COD) order
 *
 * Read-only checks (safe on a live shop): HTTPS redirect, HSTS/CSP/nosniff, compression, API health, Swagger
 * hidden, storefront pages render with no CSP violations or console errors, staff sign-in reaches the dashboard.
 * --write adds: category + product + image upload (multipart through nginx), image served from /uploads,
 * customer registration, cart, COD order, staff sees the order, the worker sends the confirmation email
 * (checked through the admin notification log), and an online-payment attempt never marks an order paid.
 *
 * Env: SMOKE_URL (required), SMOKE_ADMIN_EMAIL / SMOKE_ADMIN_PASSWORD (required), SMOKE_CA (extra CA file for a
 * self-signed staging certificate), PW_CHROME_PATH (optional browser binary). Exit code 0 = all checks passed.
 */
import { readFileSync } from "node:fs";
import http from "node:http";
import https from "node:https";
import zlib from "node:zlib";
import { chromium } from "@playwright/test";

const BASE = (process.env.SMOKE_URL || "").replace(/\/$/, "");
const ADMIN = { email: process.env.SMOKE_ADMIN_EMAIL, password: process.env.SMOKE_ADMIN_PASSWORD };
const WRITE = process.argv.includes("--write");
if (!BASE.startsWith("https://") || !ADMIN.email || !ADMIN.password) {
  console.error("Set SMOKE_URL (https://…), SMOKE_ADMIN_EMAIL and SMOKE_ADMIN_PASSWORD.");
  process.exit(2);
}
const API = `${BASE}/api/v1`;
const ca = process.env.SMOKE_CA ? readFileSync(process.env.SMOKE_CA) : undefined;
const results = [];

function check(name, ok, detail = "") {
  results.push({ name, ok: Boolean(ok), detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  — ${detail}` : ""}`);
}

/** Raw HTTPS request (no redirects followed, own CA allowed) → { status, headers, body }. */
function raw(url, { method = "GET", headers = {}, body } = {}) {
  const u = new URL(url);
  const lib = u.protocol === "https:" ? https : http;
  return new Promise((resolve, reject) => {
    const req = lib.request(u, { method, headers, ca }, (res) => {
      const chunks = [];
      res.on("data", (c) => chunks.push(c));
      res.on("end", () => resolve({ status: res.statusCode, headers: res.headers, body: Buffer.concat(chunks) }));
    });
    req.on("error", reject);
    if (body) req.write(body);
    req.end();
  });
}

async function api(path, { token, method = "GET", json, form } = {}) {
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  let body;
  if (json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(json); }
  if (form) {
    const boundary = `----smoke${Date.now()}`;
    headers["Content-Type"] = `multipart/form-data; boundary=${boundary}`;
    body = Buffer.concat([
      Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="${form.field || "file"}"; filename="${form.name}"\r\nContent-Type: ${form.type}\r\n\r\n`),
      form.data, Buffer.from(`\r\n--${boundary}--\r\n`),
    ]);
  }
  if (body) headers["Content-Length"] = Buffer.byteLength(body);
  const r = await raw(`${API}${path}`, { method, headers, body });
  const text = r.body.toString();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (r.status >= 400) throw Object.assign(new Error(`${method} ${path} → ${r.status}: ${text.slice(0, 200)}`), { status: r.status, data });
  return data;
}

/** A small valid PNG (solid colour), built without dependencies. */
function png(w = 64, h = 64) {
  const crcTable = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
  const crc = (buf) => { let c = 0xffffffff; for (const b of buf) c = crcTable[(c ^ b) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const chunk = (type, data) => { const len = Buffer.alloc(4); len.writeUInt32BE(data.length); const td = Buffer.concat([Buffer.from(type), data]); const c = Buffer.alloc(4); c.writeUInt32BE(crc(td)); return Buffer.concat([len, td, c]); };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  const row = Buffer.concat([Buffer.from([0]), Buffer.alloc(w * 3, Buffer.from([46, 125, 50]))]);
  const idat = zlib.deflateSync(Buffer.concat(Array(h).fill(row)));
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk("IHDR", ihdr), chunk("IDAT", idat), chunk("IEND", Buffer.alloc(0))]);
}

async function readOnlyChecks() {
  const host = new URL(BASE).host;
  const redirect = await raw(`http://${host}/shop`);
  check("plain HTTP redirects to HTTPS", redirect.status === 301 && redirect.headers.location === `${BASE}/shop`, `${redirect.status} → ${redirect.headers.location}`);

  const home = await raw(`${BASE}/`, { headers: { "Accept-Encoding": "gzip" } });
  check("home page answers 200 over TLS", home.status === 200);
  check("HSTS sent exactly once", /max-age=\d{7,}/.test(String(home.headers["strict-transport-security"])) && !Array.isArray(home.headers["strict-transport-security"]));
  check("pages carry a CSP and nosniff", /default-src 'self'/.test(home.headers["content-security-policy"] || "") && home.headers["x-content-type-options"] === "nosniff");
  check("pages are compressed", home.headers["content-encoding"] === "gzip");
  check("no framework fingerprint", !home.headers["x-powered-by"]);

  const health = await api("/health");
  check("API health: database reachable", health.status === "ok" && health.database === "ok");
  const products = await raw(`${API}/store/products?page_size=50`, { headers: { "Accept-Encoding": "gzip" } });
  check("API JSON is compressed, never cached", products.headers["content-encoding"] === "gzip" && products.headers["cache-control"] === "no-store",
    `${products.headers["content-encoding"]}, ${products.headers["cache-control"]}`);
  const docs = await raw(`${BASE}/docs`);
  check("Swagger is not public in production", docs.status === 404, String(docs.status));
}

async function browserChecks(browser, product) {
  const ctx = await browser.newContext({ ignoreHTTPSErrors: Boolean(ca), baseURL: BASE });
  const page = await ctx.newPage();
  const problems = [];
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  page.on("pageerror", (e) => problems.push(String(e)));

  for (const path of ["/", "/shop", "/search?q=a", "/cart", "/login", "/membership", "/pages/privacy"]) {
    const r = await page.goto(path, { waitUntil: "networkidle" });
    check(`storefront ${path} renders`, r.status() < 400 && (await page.locator("h1").count()) > 0, String(r.status()));
  }
  if (product) {
    await page.goto(`/search?q=${encodeURIComponent(product.name)}`, { waitUntil: "networkidle" });
    const img = page.locator(`img[alt*="${product.name}"]`).first();
    const loaded = await img.evaluate((el) => el.complete && el.naturalWidth > 0).catch(() => false);
    check("uploaded product image is displayed (served via /uploads)", loaded);
  }
  check("no console errors or CSP violations on storefront pages", problems.length === 0, problems.slice(0, 3).join(" | "));

  const admin = await ctx.newPage();
  await admin.goto("/login");
  await admin.getByLabel("Email").fill(ADMIN.email);
  await admin.getByLabel("Password", { exact: true }).fill(ADMIN.password);
  await admin.getByRole("button", { name: "Sign in" }).click();
  await admin.waitForURL(/\/admin$/, { timeout: 20_000 }).catch(() => {});
  check("staff sign-in reaches the dashboard", /\/admin$/.test(admin.url()), admin.url());
  const cookies = await ctx.cookies();
  const refresh = cookies.find((c) => c.name === "refresh_token");
  check("refresh cookie is Secure + HttpOnly", refresh?.secure && refresh?.httpOnly);
  await admin.reload({ waitUntil: "networkidle" });
  check("session survives a reload (cookie refresh through nginx)", /\/admin$/.test(admin.url()) && (await admin.getByRole("heading", { level: 1 }).count()) > 0);
  return { ctx, admin };
}

async function writeChecks(browser, token) {
  const id = Date.now().toString(36).toUpperCase();
  const cat = await api("/admin/categories", { token, method: "POST", json: { name: `Smoke ${id}` } });
  const product = await api("/admin/products", {
    token, method: "POST",
    json: { name: `Smoke Basmati ${id}`, category_id: cat.id, hsn_code: "1006", gst_rate: "5", price_includes_gst: true, unit: "pcs", status: "active",
            variants: [{ sku: `SMK-${id}`, sale_value: "240.00", mrp: "260.00", opening_stock: "25" }] },
  });
  const updated = await api(`/admin/products/${product.id}/images`, { token, method: "POST", form: { field: "files", name: "rice.png", type: "image/png", data: png(600, 600) } });
  const image = updated?.images?.[0];
  check("product image upload through nginx (multipart)", Boolean(image?.id || image?.url), image?.url || "");
  const imgUrl = image?.url?.startsWith("http") ? image.url : `${BASE}${image?.url}`;
  const served = await raw(imgUrl);
  check("uploads served with immutable cache + strict CSP", served.status === 200 && /immutable/.test(served.headers["cache-control"] || "") &&
    /default-src 'none'/.test(served.headers["content-security-policy"] || ""), `${served.status} ${served.headers["content-type"]}`);
  return { product, id };
}

async function purchase(browser, { product, id }, adminPage, token) {
  const ctx = await browser.newContext({ ignoreHTTPSErrors: Boolean(ca), baseURL: BASE });
  const shop = await ctx.newPage();
  const errors = [];
  shop.on("pageerror", (e) => errors.push(String(e)));
  const email = `smoke.${id.toLowerCase()}@example.com`;
  await shop.goto("/register");
  await shop.getByLabel("Full name").fill("Smoke Customer");
  await shop.getByLabel("Email").fill(email);
  await shop.getByLabel("Password", { exact: true }).fill("Smoke-Pass-123");
  await shop.getByLabel("Confirm password").fill("Smoke-Pass-123");
  await shop.getByRole("button", { name: "Create account" }).click();
  await shop.waitForURL((u) => !u.pathname.startsWith("/register"), { timeout: 20_000 });
  check("customer registration", !shop.url().includes("/register"), shop.url());
  const popup = shop.getByTestId("membership-popup");
  if (await popup.waitFor({ state: "visible", timeout: 3_000 }).then(() => true).catch(() => false)) await popup.getByRole("button", { name: "Not now" }).click();

  const stepper = shop.getByRole("group", { name: `Quantity of ${product.name} in cart` });
  async function toCheckout() {
    await shop.goto(`/search?q=${encodeURIComponent(product.name)}`);
    for (let i = 0; i < 10 && !(await stepper.isVisible()); i++) {
      await shop.getByRole("button", { name: `Add ${product.name} to cart` }).click({ timeout: 3_000 }).catch(() => {});
      await stepper.waitFor({ state: "visible", timeout: 2_000 }).catch(() => {});
    }
    const added = await stepper.isVisible();
    await shop.goto("/cart");
    await shop.getByTestId("go-checkout").filter({ visible: true }).click();
    await shop.waitForURL(/\/checkout$/);
    return added;
  }
  check("add to cart", await toCheckout());
  await shop.getByLabel("Full name").fill("Smoke Customer");
  await shop.getByLabel("Mobile number").fill("9812345678");
  await shop.getByLabel("House / flat, street").fill("4 Lake View Road");
  await shop.getByLabel("City").fill("Bengaluru");
  await shop.getByLabel("PIN code").fill("560034");
  await shop.getByLabel("State").selectOption("29");
  await shop.getByRole("button", { name: "Save and use this address" }).click();

  // Online payment: whatever the browser does, the order is only "paid" once Razorpay's signed confirmation arrives.
  await shop.getByTestId("pay-online").filter({ visible: true }).click();
  await shop.getByTestId("place-order").filter({ visible: true }).click();
  // Either Razorpay's checkout opens (gateway reachable) or the customer is moved to the saved order (gateway down).
  const outcome = await Promise.race([
    shop.waitForEvent("request", { predicate: (r) => r.url().startsWith("https://checkout.razorpay.com"), timeout: 20_000 }).then(() => "razorpay"),
    shop.waitForURL(/\/account\/orders\/\d+$/, { timeout: 20_000 }).then(() => "order-page"),
  ]).catch(() => "nothing happened");
  let fallback = "Razorpay checkout opened";
  if (outcome !== "razorpay") {
    const told = await shop.getByText("We couldn't start the payment").waitFor({ timeout: 3_000 }).then(() => true).catch(() => false);
    check("gateway down: customer is taken to the saved order and told why", outcome === "order-page" && told, `${outcome} ${shop.url()}`);
    fallback = "gateway unreachable";
  }
  const custToken = (await api("/auth/login", { method: "POST", json: { email, password: "Smoke-Pass-123" } })).access_token;
  const mine = await api("/orders?page_size=20", { token: custToken });
  const items = mine.items || mine;
  check("online attempt never marks an order paid without Razorpay's signed confirmation", items.every((o) => o.payment_status !== "paid"),
    `${fallback}; ${items.map((o) => `${o.order_number}:${o.status}/${o.payment_status}`).join(", ") || "no order"}`);

  await toCheckout();
  await shop.getByTestId("pay-cod").filter({ visible: true }).click();
  await shop.getByTestId("place-order").filter({ visible: true }).click();
  const done = shop.getByTestId("order-done").filter({ visible: true });
  await done.waitFor({ timeout: 20_000 }).catch(() => {});
  const confirmed = (await done.textContent().catch(() => "")) || "";
  check("cash-on-delivery order placed", confirmed.includes("Your order is confirmed"));
  const number = (await shop.getByTestId("order-number").filter({ visible: true }).textContent().catch(() => ""))?.trim();

  const found = await api(`/admin/orders?q=${encodeURIComponent(number || "none")}`, { token });
  const order = (found.items || [])[0];
  check("staff can find the order", Boolean(order), number);
  if (order) {
    await adminPage.goto(`/admin/orders/${order.id}`, { waitUntil: "networkidle" });
    check("admin order page shows it", (await adminPage.getByRole("heading", { level: 1 }).textContent()).includes(number));
  }
  // The worker sends queued mail every 30 s.
  let sent = false;
  for (let i = 0; i < 24 && !sent; i++) {
    const log = await api(`/admin/notifications/outbox?q=${encodeURIComponent(email)}&page_size=50`, { token }).catch(() => ({ items: [] }));
    sent = (log.items || []).some((n) => n.status === "sent");
    if (!sent) await new Promise((r) => setTimeout(r, 5_000));
  }
  check("worker delivered the customer's email", sent);
  check("no page errors during the purchase", errors.length === 0, errors.slice(0, 2).join(" | "));
  await ctx.close();
}

const main = async () => {
  await readOnlyChecks();
  const token = (await api("/auth/login", { method: "POST", json: ADMIN })).access_token;
  const browser = await chromium.launch(process.env.PW_CHROME_PATH ? { executablePath: process.env.PW_CHROME_PATH } : {});
  try {
    const created = WRITE ? await writeChecks(browser, token) : null;
    const { admin } = await browserChecks(browser, created?.product);
    if (WRITE) await purchase(browser, created, admin, token);
  } finally {
    await browser.close();
  }
  const failed = results.filter((r) => !r.ok);
  console.log(`\n${results.length - failed.length}/${results.length} checks passed${WRITE ? " (with --write)" : ""}`);
  process.exit(failed.length ? 1 : 0);
};
main().catch((e) => { console.error("smoke test crashed:", e); process.exit(1); });
