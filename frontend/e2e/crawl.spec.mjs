import { expect, test } from "@playwright/test";
import { SUPER_ADMIN, apiAs, signIn, uniqueCustomer } from "./helpers.mjs";

/**
 * Opens every page of the app (65 routes + tab variants) as the right kind of user, on a desktop and on a phone screen,
 * and checks each one: no JavaScript errors, no console errors, no server errors from the API, a page heading,
 * and — on the phone — nothing wider than the screen.
 */
const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toUpperCase();
const API = process.env.E2E_API_URL || "http://localhost:8000/api/v1";
const PHONE = { width: 390, height: 844 };
const DESKTOP = { width: 1366, height: 900 };

let ids;
test.beforeAll(async () => {
  const id = uid();
  const api = await apiAs(SUPER_ADMIN);
  const cat = await api.post("/admin/categories", { name: `Crawl ${id}` });
  const product = await api.post("/admin/products", {
    name: `Crawl Basmati ${id}`, category_id: cat.id, hsn_code: "1006", gst_rate: "5", price_includes_gst: true, unit: "pcs", status: "active",
    variants: [{ sku: `CRW-${id}`, sale_value: "300.00", mrp: "350.00", opening_stock: "30", purchase_cost: "220.00" }],
  });
  const c = uniqueCustomer();
  await fetch(`${API}/auth/register`, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ full_name: c.name, email: c.email, phone: c.phone, password: c.password }) });
  const cust = await apiAs(c);
  await cust.post("/account/addresses", { label: "Home", full_name: c.name, phone: "9811122233", line1: "7 Temple Street", city: "Bengaluru",
    state: "Karnataka", state_code: "29", pincode: "560011", is_default: true });
  await cust.put("/cart/items", { variant_id: product.variants[0].id, quantity: "2" });
  const addr = (await cust.get("/account/addresses"))[0].id;
  const q = await cust.get(`/cart?address_id=${addr}`);
  const order = await cust.post("/orders", { payment_method: "cod", address_id: addr, expected_total: q.quote.totals.grand_total });
  const partner = await api.post("/admin/shipping/partners", { name: `E2E Crawl Courier ${id}`, tracking_url: "https://t.example.com/{tracking}" });
  for (const s of ["processing", "packed"]) await api.post(`/admin/orders/${order.id}/status`, { status: s });
  await api.post(`/admin/orders/${order.id}/ship`, { partner_id: partner.id, tracking_number: `CRAWL${id}` });
  await api.post(`/admin/orders/${order.id}/shipment-events`, { status: "delivered" });
  await api.put(`/admin/shipping/partners/${partner.id}`, { name: partner.name, tracking_url: partner.tracking_url, is_active: false });
  const ret = await cust.post(`/orders/${order.id}/returns`, { items: [{ order_item_id: order.items[0].id, quantity: "1" }], reason: "damaged" });
  await cust.put("/cart/items", { variant_id: product.variants[0].id, quantity: "1" });            // something in the cart for /checkout
  const supplier = await api.post("/admin/suppliers", { name: `Crawl Supplier ${id}`, state_code: "29" });
  const po = await api.post("/admin/purchase-orders", { supplier_id: supplier.id, items: [{ variant_id: product.variants[0].id, quantity: "5", unit_cost: "200" }] });
  const couponBody = { code: `E2ECRAWL${id}`, discount_type: "fixed", discount_value: "10", is_active: false };
  const coupon = await api.post("/admin/coupons", couponBody);
  const plan = (await api.get("/admin/memberships/plans"))[0] ?? null;
  const users = await api.get(`/admin/customers?q=${encodeURIComponent(c.email)}`);
  ids = { product, cat, order, ret, supplier, po, coupon, plan, customerId: users.items[0].id, customer: c };
});

function adminPages() {
  const reports = ["sales", "products", "categories", "customers", "memberships", "vouchers", "gst", "inventory", "purchases", "pnl"];
  return [
    "/admin", "/admin/audit-logs", "/admin/banners", "/admin/brands", "/admin/categories", "/admin/coupons", `/admin/coupons/${ids.coupon.id}`,
    "/admin/coupons/new", "/admin/customers", `/admin/customers/${ids.customerId}`, "/admin/inventory", "/admin/inventory/ledger", "/admin/invoices",
    "/admin/memberships", "/admin/memberships/members", ...(ids.plan ? [`/admin/memberships/plans/${ids.plan.id}`] : []), "/admin/memberships/plans/new",
    "/admin/notifications", "/admin/notifications?tab=offers", "/admin/notifications?tab=log", "/admin/orders", `/admin/orders/${ids.order.id}`,
    "/admin/pages", "/admin/pages/about", "/admin/payments", "/admin/pricing", "/admin/products", `/admin/products/${ids.product.id}`, "/admin/products/new",
    "/admin/purchases", `/admin/purchases/${ids.po.id}`, "/admin/purchases/new", "/admin/returns", `/admin/returns/${ids.ret.id}`, "/admin/reviews",
    "/admin/roles", "/admin/settings", "/admin/shipping", "/admin/shipping?tab=methods", "/admin/shipping?tab=pincodes", "/admin/shipping?tab=partners",
    "/admin/shipping?tab=report", "/admin/staff", "/admin/suppliers", `/admin/suppliers/${ids.supplier.id}`,
    ...reports.map((r) => `/admin/reports?r=${r}`),
  ];
}

function customerPages() {
  return ["/account", "/account/addresses", "/account/coupons", "/account/invoices", "/account/membership", "/account/notifications", "/account/orders",
    `/account/orders/${ids.order.id}`, "/account/payments", "/account/recently-viewed", "/account/returns", "/account/security", "/account/wishlist",
    "/cart", "/checkout", "/wishlist"];
}

function storePages() {
  return ["/", "/shop", `/category/${ids.cat.slug}`, `/search?q=${encodeURIComponent("Crawl Basmati")}`, `/product/${ids.product.slug}`, "/compare",
    "/membership", "/pages/about", "/pages/contact", "/pages/privacy", "/pages/terms", "/pages/returns", "/login", "/register", "/cart"];
}

/** Visit each path and collect every problem instead of stopping at the first one. */
async function crawl(page, paths, viewport) {
  await page.setViewportSize(viewport);
  const problems = [];
  let current = "";
  page.on("pageerror", (e) => problems.push(`${current}: JS error ${e.message}`));
  page.on("console", (m) => {
    if (m.type() === "error") problems.push(`${current}: console ${m.text().slice(0, 200)}`);
  });
  page.on("response", (r) => {
    if (r.url().includes("/api/v1/") && r.status() >= 500) problems.push(`${current}: API ${r.status()} ${r.url()}`);
  });
  for (const path of paths) {
    current = `${path} @${viewport.width}`;
    await page.goto(path);
    const popup = page.getByTestId("membership-popup");
    if (await popup.isVisible().catch(() => false)) await popup.getByRole("button", { name: "Not now" }).click();
    const h1 = page.getByRole("heading", { level: 1 }).filter({ visible: true }).first();
    if (!(await h1.isVisible({ timeout: 10_000 }).catch(() => false)) && !(await h1.waitFor({ timeout: 10_000 }).then(() => true).catch(() => false))) {
      problems.push(`${current}: no page heading`);
    }
    await page.waitForLoadState("networkidle").catch(() => {});
    if (await page.getByText(/Application error|Something went wrong|This page could not be found/).filter({ visible: true }).count()) {
      problems.push(`${current}: error page shown`);
    }
    const [sw, cw, culprit] = await page.evaluate(() => {
      const W = document.documentElement.clientWidth;
      let worst = null;
      for (const el of document.querySelectorAll("body *")) {
        const r = el.getBoundingClientRect();
        if (r.width > 0 && r.right > W + 1 && (!worst || r.right > worst.r)) {
          worst = { r: r.right, d: `${el.tagName.toLowerCase()}${el.id ? "#" + el.id : ""}.${String(el.className?.baseVal ?? el.className ?? "").split(" ").slice(0, 4).join(".")}` };
        }
      }
      return [document.documentElement.scrollWidth, W, worst?.d ?? (document.body.style.cssText || "?")];
    });
    if (sw > cw + 1) problems.push(`${current}: ${sw - cw}px wider than the screen (${culprit})`);
  }
  return problems;
}

for (const [label, viewport] of [["desktop", DESKTOP], ["phone", PHONE]]) {
  test(`every admin page works (${label})`, async ({ page }) => {
    test.setTimeout(300_000);
    await signIn(page, SUPER_ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    expect(await crawl(page, adminPages(), viewport)).toEqual([]);
  });

  test(`every customer and store page works signed in (${label})`, async ({ page }) => {
    test.setTimeout(240_000);
    await signIn(page, ids.customer);
    await expect(page).toHaveURL(/\/account$/);
    expect(await crawl(page, [...customerPages(), ...storePages().filter((p) => !["/login", "/register"].includes(p))], viewport)).toEqual([]);
  });

  test(`every store page works for guests (${label})`, async ({ page }) => {
    test.setTimeout(180_000);
    expect(await crawl(page, storePages(), viewport)).toEqual([]);
  });
}
