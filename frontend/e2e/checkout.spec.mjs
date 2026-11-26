import { expect, test } from "@playwright/test";
import { SUPER_ADMIN, apiAs, registerCustomer, signIn, uniqueCustomer } from "./helpers.mjs";

const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toUpperCase();
const coupons = [];

test.afterAll(async () => {
  const api = await apiAs(SUPER_ADMIN);
  for (const c of coupons) await api.put(`/admin/coupons/${c.id}`, { ...c.body, is_active: false }).catch(() => {});
});

async function product(api, id, { price = "250.00", mrp = "275.00", stock = "10", name = `Cold Pressed Oil ${id}` } = {}) {
  const cat = await api.post("/admin/categories", { name: `Pantry ${id}` });
  return api.post("/admin/products", {
    name, category_id: cat.id, hsn_code: "1508", gst_rate: "5", price_includes_gst: true, unit: "pcs", status: "active",
    variants: [{ sku: `OIL-${id}`, sale_value: price, mrp, opening_stock: stock }],
  });
}

/** The membership popup loads asynchronously after sign-up (only when plans are on offer). Wait for it
 *  briefly and close it, so it can't open on top of a later click. */
async function dismissPopup(page) {
  const popup = page.getByTestId("membership-popup");
  const shown = await popup.waitFor({ state: "visible", timeout: 4_000 }).then(() => true).catch(() => false);
  if (shown) {
    await popup.getByRole("button", { name: "Not now" }).click();
    await expect(popup).toBeHidden();
  }
}

async function addAddress(page) {
  await page.getByLabel("Full name").fill("Meera Iyer");
  await page.getByLabel("Mobile number").fill("9812345678");
  await page.getByLabel("House / flat, street").fill("4 Lake View Road");
  await page.getByLabel("City").fill("Bengaluru");
  await page.getByLabel("PIN code").fill("560034");
  await page.getByLabel("State").selectOption("29");
  await page.getByRole("button", { name: "Save and use this address" }).click();
  await expect(page.getByTestId("address-choice").filter({ visible: true }).first()).toBeVisible();
}

test.describe("Phase 8 · Cart, checkout, payments & orders", () => {
  test("payment gateway unreachable at checkout → customer lands on the saved order and can pay from there", async ({ page }) => {
    test.setTimeout(120_000);
    const id = uid();
    const p = await product(await apiAs(SUPER_ADMIN), id);
    await registerCustomer(page, uniqueCustomer());
    await dismissPopup(page);
    await page.goto(`/product/${p.slug}`);
    await page.getByTestId("add-to-cart").filter({ visible: true }).click();
    await expect(page.getByTestId("header-cart").filter({ visible: true })).toHaveAccessibleName("Cart (1)");
    await page.goto("/checkout");
    await addAddress(page);
    await page.getByTestId("pay-online").filter({ visible: true }).click();

    // the gateway is down for the first attempt only (Phase 12: found in the production rehearsal)
    let failures = 0;
    await page.route("**/api/v1/orders/*/pay", (route) => (failures++ === 0
      ? route.fulfill({ status: 502, contentType: "application/json", body: JSON.stringify({ detail: "The payment service is not reachable right now.", code: "gateway_error" }) })
      : route.continue()));
    await page.getByTestId("place-order").filter({ visible: true }).click();
    await expect(page.getByText("We couldn't start the payment")).toBeVisible();
    await expect(page).toHaveURL(/\/account\/orders\/\d+$/);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Awaiting payment");

    await page.getByTestId("pay-now").filter({ visible: true }).click();                 // the gateway is back
    await page.getByTestId("test-gateway").filter({ visible: true }).getByTestId("test-pay").click();
    await expect(page.getByText("Payment received. Your order is confirmed!")).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Paid");
  });

  test("guest cart → sign up (cart merged) → online checkout → failed payment → pay again → tracked order", async ({ page }) => {
    test.setTimeout(150_000);
    const id = uid();
    const api = await apiAs(SUPER_ADMIN);
    const p = await product(api, id);

    // ---- guest adds to cart from the product page
    await page.goto(`/product/${p.slug}`);
    await page.getByRole("button", { name: "Increase quantity" }).click();
    await page.getByTestId("add-to-cart").filter({ visible: true }).click();
    await expect(page.getByTestId("header-cart").filter({ visible: true })).toHaveAccessibleName("Cart (2)");
    await page.getByTestId("header-cart").filter({ visible: true }).click();
    await expect(page.getByTestId("cart-line").filter({ visible: true })).toContainText(p.name);
    await expect(page.getByTestId("grand-total").filter({ visible: true })).toContainText("₹500.00");            // 2 × 250, free shipping from ₹499
    await page.getByTestId("cart-line").filter({ visible: true }).getByRole("button", { name: "Decrease quantity" }).click();
    await expect(page.getByTestId("grand-total").filter({ visible: true })).toContainText("₹290.00");            // 250 + ₹40 shipping
    await expect(page.getByRole("link", { name: "Sign in to check out" })).toBeVisible();

    // ---- sign up; the browser cart moves into the account
    const c = uniqueCustomer();
    await registerCustomer(page, c);
    await dismissPopup(page);
    await page.goto("/cart");
    await expect(page.getByTestId("cart-line").filter({ visible: true })).toHaveCount(1);
    await expect(page.getByTestId("grand-total").filter({ visible: true })).toContainText("₹290.00");
    await page.getByTestId("cart-line").filter({ visible: true }).getByRole("button", { name: "Increase quantity" }).click();
    await expect(page.getByTestId("grand-total").filter({ visible: true })).toContainText("₹500.00");
    await page.getByTestId("go-checkout").filter({ visible: true }).click();

    // ---- checkout: add an address, pay online
    await expect(page).toHaveURL(/\/checkout$/);
    await addAddress(page);
    await page.getByTestId("pay-online").filter({ visible: true }).click();
    await expect(page.getByTestId("total-cgst").filter({ visible: true })).toBeVisible();
    await page.getByTestId("place-order").filter({ visible: true }).click();
    const gw = page.getByTestId("test-gateway").filter({ visible: true });
    await expect(gw).toContainText("₹500.00");
    await gw.getByRole("button", { name: "Simulate a failed payment" }).click();
    await expect(page.getByText(/Payment failed/)).toBeVisible();
    await expect(page).toHaveURL(/\/account\/orders\/\d+$/);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Awaiting payment");
    await expect(page.getByText(/didn't go through/)).toBeVisible();

    // ---- pay again from the order page (UPI → card)
    await page.getByTestId("pay-now").filter({ visible: true }).click();
    await gw.getByText("Credit / debit card").click();
    await gw.getByTestId("test-pay").click();
    await expect(page.getByText("Payment received. Your order is confirmed!")).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Confirmed");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Paid");
    await expect(page.getByTestId("tracker").filter({ visible: true })).toContainText("Confirmed");
    await expect(page.getByTestId("payments").filter({ visible: true })).toContainText("Card");
    await expect(page.getByTestId("payments").filter({ visible: true })).toContainText("Failed");

    // ---- My orders, stats and payment history
    await page.getByRole("link", { name: "My orders" }).first().click();
    await expect(page.getByTestId("orders-list").filter({ visible: true })).toContainText("Confirmed");
    await expect(page.getByTestId("order-stats").filter({ visible: true })).toContainText("₹500.00");
    await page.getByRole("link", { name: "Payments" }).click();
    await expect(page.getByRole("table", { name: "Payment history" })).toContainText("Paid");
    await expect(page.getByRole("table", { name: "Payment history" })).toContainText("Failed");
  });

  test("voucher + COD pickup → staff fulfils, refunds part → customer sees it; customer cancels another order", async ({ page, browser }) => {
    test.setTimeout(150_000);
    const id = uid();
    const api = await apiAs(SUPER_ADMIN);
    const p = await product(api, id, { price: "120.00", mrp: "150.00" });
    const body = { code: `E2EPICK${id}`, discount_type: "fixed", discount_value: "20" };
    coupons.push({ id: (await api.post("/admin/coupons", body)).id, body });

    // ---- customer: card "Add", voucher, pickup + cash on delivery
    const ctx = await browser.newContext();
    const shop = await ctx.newPage();
    const c = uniqueCustomer();
    await registerCustomer(shop, c);
    await dismissPopup(shop);
    await shop.goto(`/search?q=${encodeURIComponent(p.name)}`);
    const stepper = shop.getByRole("group", { name: `Quantity of ${p.name} in cart` });
    // the result cards can be on screen a moment before the page is interactive: click until the card turns into a stepper
    await expect(async () => {
      if (!(await stepper.isVisible())) await shop.getByRole("button", { name: `Add ${p.name} to cart` }).click({ timeout: 2_000 });
      await expect(stepper).toBeVisible({ timeout: 2_000 });
    }).toPass({ timeout: 20_000 });
    await expect(stepper.getByTestId("qty")).toHaveText("1");
    await stepper.getByRole("button", { name: "Increase quantity" }).click();
    await expect(shop.getByTestId("header-cart").filter({ visible: true })).toHaveAccessibleName("Cart (2)");
    await shop.goto("/cart");
    await shop.getByLabel("Have a voucher?").fill("nope");
    await shop.getByRole("button", { name: "Apply" }).click();
    await expect(shop.locator("#voucher-error")).toBeVisible();
    await shop.getByLabel("Have a voucher?").fill(body.code);
    await shop.getByRole("button", { name: "Apply" }).click();
    await expect(shop.getByTestId("applied-voucher").filter({ visible: true })).toHaveText(body.code);
    await expect(shop.getByTestId("total-voucher").filter({ visible: true })).toContainText("₹20.00");
    await expect(shop.getByTestId("grand-total").filter({ visible: true })).toContainText("₹260.00");             // 240 − 20 + 40 shipping
    await shop.getByTestId("go-checkout").filter({ visible: true }).click();
    await shop.getByTestId("ship-pickup").filter({ visible: true }).click();
    await expect(shop.getByTestId("grand-total").filter({ visible: true })).toContainText("₹220.00");             // pickup: no shipping
    await shop.getByTestId("pay-cod").filter({ visible: true }).click();
    await shop.getByLabel("Note for the store (optional)").fill("Will collect after 6 pm");
    await shop.getByTestId("place-order").filter({ visible: true }).click();
    await expect(shop.getByTestId("order-done").filter({ visible: true })).toContainText("Your order is confirmed");
    const number = (await shop.getByTestId("order-number").filter({ visible: true }).textContent()).trim();

    // ---- staff: find it, fulfil, collect cash, refund part
    await signIn(page, SUPER_ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await expect(page.getByTestId("order-counters").filter({ visible: true })).toBeVisible();
    await page.getByRole("link", { name: "Orders", exact: true }).click();
    await page.getByLabel("Order no., name, email or phone").fill(number);
    await page.getByRole("row", { name: new RegExp(number) }).click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Cash on delivery");
    await expect(page.getByText("Customer note: Will collect after 6 pm")).toBeVisible();
    await expect(page.getByTestId("gross-profit").filter({ visible: true })).toBeVisible();                       // super admin sees cost & profit
    await page.getByTestId("to-processing").filter({ visible: true }).click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Processing");
    await page.getByTestId("to-packed").filter({ visible: true }).click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Packed");
    await page.getByLabel("Status note").fill("Handed over at counter");
    await page.getByTestId("to-delivered").filter({ visible: true }).click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Delivered");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Paid");
    await page.getByTestId("refund-order").filter({ visible: true }).click();
    const dlg = page.getByRole("dialog");
    await dlg.getByLabel("Amount (₹)").fill("100");
    await dlg.getByLabel("Reason").fill("One bottle leaking");
    await dlg.getByRole("button", { name: "Refund" }).click();
    await expect(dlg.getByText("Add the UPI / bank reference")).toBeVisible();
    await dlg.getByLabel("Reference").fill("UPI998877");
    await dlg.getByRole("button", { name: "Refund" }).click();
    await expect(page.getByText("₹100.00 refunded")).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Partly refunded");

    // ---- customer sees the tracked, part-refunded order
    await shop.goto("/account/orders");
    await shop.getByRole("link", { name: new RegExp(number) }).click();
    await expect(shop.getByTestId("tracker").filter({ visible: true })).toContainText("Collected");
    await expect(shop.getByTestId("order-refunded").filter({ visible: true })).toContainText("₹100.00");
    await expect(shop.getByTestId("payments").filter({ visible: true })).toContainText("UPI998877");
    await expect(shop.getByText("unit_purchase_cost")).toHaveCount(0);

    // ---- customer cancels a fresh COD order; stock goes back
    const cust = await apiAs(c);
    await cust.put("/cart/items", { variant_id: p.variants[0].id, quantity: "1" });
    const q = await cust.get("/cart?shipping_method=pickup");
    const o2 = await cust.post("/orders", { payment_method: "cod", shipping_method: "pickup", expected_total: q.quote.totals.grand_total });
    await shop.goto(`/account/orders/${o2.id}`);
    await shop.getByTestId("cancel-order").filter({ visible: true }).click();
    await shop.getByRole("dialog").getByLabel("Reason").fill("Bought it elsewhere");
    await shop.getByRole("dialog").getByRole("button", { name: "Cancel order" }).click();
    await expect(shop.getByText("Order cancelled")).toBeVisible();
    await expect(shop.getByRole("heading", { level: 1 })).toContainText("Cancelled");
    await expect(shop.getByTestId("cancel-order").filter({ visible: true })).toHaveCount(0);
    await ctx.close();
  });
});
