import { expect, test } from "@playwright/test";
import { SUPER_ADMIN, apiAs, registerCustomer, uniqueCustomer } from "./helpers.mjs";

test("mobile: auth pages and dashboard menu work on a phone viewport", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();

  await registerCustomer(page, uniqueCustomer());
  const addressesLink = page.getByRole("link", { name: "Addresses", exact: true });
  await expect(addressesLink).not.toBeInViewport(); // sidebar is off-canvas on mobile
  await page.getByRole("button", { name: "Toggle menu" }).click();
  await expect(addressesLink).toBeInViewport();
  await addressesLink.click();
  await expect(page).toHaveURL(/\/account\/addresses$/);
  await expect(page.getByText("No saved addresses")).toBeVisible();

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflow).toBe(false);
});

test("mobile: shopping on a phone — category menu, search, filters dialog, no sideways scroll", async ({ page }) => {
  const id = `${Date.now().toString(36)}m`;
  const api = await apiAs(SUPER_ADMIN);
  const cat = await api.post("/admin/categories", { name: `Snacks ${id}` });
  for (const [n, s] of [["Banana Chips", "40"], ["Murukku", "55"]]) {
    await api.post("/admin/products", { name: `${n} ${id}`, category_id: cat.id, hsn_code: "2106", gst_rate: "5", price_includes_gst: true,
      unit: "pcs", status: "active", variants: [{ sku: `${n.slice(0, 2)}-${id}`.toUpperCase(), sale_value: s, mrp: "60", opening_stock: "5" }] });
  }
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Sign in" }).or(page.getByRole("link", { name: "Sign in" }))).toBeInViewport();
  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("navigation", { name: "Mobile categories" }).getByRole("link", { name: `Snacks ${id}` }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(`Snacks ${id}`);
  await expect(page.getByRole("main").getByRole("article")).toHaveCount(2);
  await page.getByRole("button", { name: "Filters" }).click();
  await page.getByRole("dialog").getByRole("form", { name: "Price range" }).getByLabel("Max ₹").fill("45");
  await page.getByRole("dialog").getByRole("button", { name: "Go" }).click();
  await expect(page.getByRole("main").getByRole("article")).toHaveCount(1);
  const search = page.getByRole("combobox", { name: "Search products" });
  await search.fill(`murukku ${id}`);
  await search.press("Enter");
  await expect(page.getByTestId("result-count").filter({ visible: true })).toHaveText("1 product");
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
});


test("mobile: add to cart, cart and checkout fit a phone screen", async ({ page }) => {
  const id = `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toUpperCase();
  const api = await apiAs(SUPER_ADMIN);
  const cat = await api.post("/admin/categories", { name: `Mobile Cart ${id}` });
  const p = await api.post("/admin/products", {
    name: `Basmati Rice 5 kg ${id}`, category_id: cat.id, hsn_code: "1006", gst_rate: "5", price_includes_gst: true, unit: "pcs", status: "active",
    variants: [{ sku: `RICE-${id}`, sale_value: "560.00", mrp: "650.00", opening_stock: "8" }],
  });
  await registerCustomer(page, uniqueCustomer());
  const popup = page.getByTestId("membership-popup");
  if (await popup.waitFor({ state: "visible", timeout: 4_000 }).then(() => true).catch(() => false)) {
    await popup.getByRole("button", { name: "Not now" }).click();
    await expect(popup).toBeHidden();
  }
  await page.goto(`/product/${p.slug}`);
  await page.getByTestId("add-to-cart").click();
  await expect(page.getByTestId("header-cart").filter({ visible: true })).toHaveAccessibleName("Cart (1)");
  await page.goto("/cart");
  await expect(page.getByTestId("grand-total").filter({ visible: true })).toContainText("₹560.00");
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
  await page.getByTestId("go-checkout").filter({ visible: true }).click();
  await expect(page.getByRole("heading", { name: "Delivery" })).toBeVisible();
  await expect(page.getByTestId("place-order").filter({ visible: true })).toBeDisabled();   // no address yet
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
});

test("mobile: order tracking, invoice and returns fit a phone screen", async ({ page }) => {
  const id = `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toUpperCase();
  const api = await apiAs(SUPER_ADMIN);
  const cat = await api.post("/admin/categories", { name: `Mobile Ship ${id}` });
  const p = await api.post("/admin/products", {
    name: `Toor Dal 1 kg ${id}`, category_id: cat.id, hsn_code: "0713", gst_rate: "5", price_includes_gst: true, unit: "pcs", status: "active",
    variants: [{ sku: `DAL-${id}`, sale_value: "180.00", mrp: "199.00", opening_stock: "5" }],
  });
  const partner = await api.post("/admin/shipping/partners", { name: `E2E Mobile Courier ${id}`, tracking_url: "https://track.example.com/{tracking}" });
  const c = uniqueCustomer();
  await registerCustomer(page, c);
  const cust = await apiAs(c);
  const addr = await cust.post("/account/addresses", { label: "Home", full_name: "Arjun Das", phone: "9822233344", line1: "22 Park Lane",
    city: "Kolkata", state: "West Bengal", state_code: "19", pincode: "700016", is_default: true });
  await cust.put("/cart/items", { variant_id: p.variants[0].id, quantity: "3" });
  const q = await cust.get(`/cart?address_id=${addr.id}`);
  const o = await cust.post("/orders", { payment_method: "cod", address_id: addr.id, expected_total: q.quote.totals.grand_total });
  for (const s of ["processing", "packed"]) await api.post(`/admin/orders/${o.id}/status`, { status: s });
  await api.post(`/admin/orders/${o.id}/ship`, { partner_id: partner.id, tracking_number: `M${id}` });
  await api.post(`/admin/orders/${o.id}/shipment-events`, { status: "delivered" });
  const popup = page.getByTestId("membership-popup");
  if (await popup.waitFor({ state: "visible", timeout: 4_000 }).then(() => true).catch(() => false)) {
    await popup.getByRole("button", { name: "Not now" }).click();
  }
  await page.goto(`/account/orders/${o.id}`);
  await expect(page.getByTestId("shipment").filter({ visible: true })).toContainText(`M${id}`);
  await expect(page.getByTestId("documents").filter({ visible: true })).toContainText("Tax invoice");
  await expect(page.getByTestId("return-items").filter({ visible: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
});
