import { expect, test } from "@playwright/test";
import { SUPER_ADMIN, apiAs, registerCustomer, signIn, uniqueCustomer } from "./helpers.mjs";

const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toUpperCase();
const ADDR = { label: "Home", full_name: "Kavya Menon", phone: "9811122233", line1: "7 Temple Street", city: "Bengaluru", state: "Karnataka",
  state_code: "29", pincode: "560011", is_default: true };
const visible = (page, id) => page.getByTestId(id).filter({ visible: true });

async function dismissPopup(page) {
  const popup = page.getByTestId("membership-popup");
  if (await popup.waitFor({ state: "visible", timeout: 4_000 }).then(() => true).catch(() => false)) {
    await popup.getByRole("button", { name: "Not now" }).click();
    await expect(popup).toBeHidden();
  }
}

async function product(api, id, price = "300.00") {
  const cat = await api.post("/admin/categories", { name: `Dairy ${id}` });
  return api.post("/admin/products", {
    name: `Paneer 500 g ${id}`, category_id: cat.id, hsn_code: "0406", gst_rate: "5", price_includes_gst: true, unit: "pcs", status: "active",
    variants: [{ sku: `PAN-${id}`, sale_value: price, mrp: "320.00", opening_stock: "10", purchase_cost: "220.00" }],
  });
}

async function codOrder(customer, variantId, qty = "2") {
  await customer.put("/cart/items", { variant_id: variantId, quantity: qty });
  const addr = (await customer.get("/account/addresses"))[0].id;
  const q = await customer.get(`/cart?address_id=${addr}`);
  return customer.post("/orders", { payment_method: "cod", address_id: addr, expected_total: q.quote.totals.grand_total });
}

test.describe("Phase 9 · Shipping, invoices & returns", () => {
  test("staff ship with a delivery partner → invoice PDF → delivered → customer returns one → staff refund with credit note", async ({ page, browser }) => {
    test.setTimeout(180_000);
    const id = uid();
    const api = await apiAs(SUPER_ADMIN);
    const p = await product(api, id);

    // ---- customer with an address and a cash-on-delivery order (2 × ₹300, free delivery)
    const ctx = await browser.newContext({ acceptDownloads: true });
    const shop = await ctx.newPage();
    const c = uniqueCustomer();
    await registerCustomer(shop, c);
    await dismissPopup(shop);
    const cust = await apiAs(c);
    await cust.post("/account/addresses", ADDR);
    const order = await codOrder(cust, p.variants[0].id);

    // ---- staff: add a delivery partner from the Shipping screen
    await signIn(page, SUPER_ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await page.goto("/admin/shipping?tab=partners");
    await page.getByTestId("add-partner").click();
    const dlg = page.getByRole("dialog");
    await dlg.getByLabel("Name").fill(`E2E Courier ${id}`);
    await dlg.getByLabel("Tracking link").fill("https://track.example.com/{tracking}");
    await dlg.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("table", { name: "Delivery partners" })).toContainText(`E2E Courier ${id}`);

    // ---- process, pack, ship
    await page.goto(`/admin/orders/${order.id}`);
    await page.getByTestId("to-processing").click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Processing");
    await page.getByTestId("to-packed").click();
    await expect(page.getByTestId("ship-form")).toBeVisible();
    await page.getByLabel("Delivery partner").selectOption({ label: `E2E Courier ${id}` });
    await page.getByLabel("Tracking / AWB number").fill(`AWB${id}`);
    await page.getByTestId("ship-order").click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Shipped");
    await expect(page.getByTestId("shipment")).toContainText(`AWB${id}`);
    const docs = page.getByTestId("documents");
    await expect(docs).toContainText("Tax invoice");                                   // issued at dispatch
    const dl = page.waitForEvent("download");
    await docs.getByRole("button", { name: /Download INV/ }).click();
    expect((await dl).suggestedFilename()).toMatch(/^INV-\d{4}-\d{2}-\d+\.pdf$/);

    // ---- delivery updates
    await page.getByLabel("Update", { exact: true }).selectOption("out_for_delivery");
    await page.getByLabel("Location (optional)").fill("Basavanagudi");
    await page.getByTestId("add-update").click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Out for delivery");
    await page.getByLabel("Update", { exact: true }).selectOption("delivered");
    await page.getByTestId("add-update").click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Delivered");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Paid");       // cash collected

    // ---- customer: tracking, invoice download, return one pack
    await shop.goto(`/account/orders/${order.id}`);
    await expect(shop.getByTestId("shipment")).toContainText("Basavanagudi");
    await expect(shop.getByRole("link", { name: /Track/ })).toHaveAttribute("href", `https://track.example.com/AWB${id}`);
    const dl2 = shop.waitForEvent("download");
    await shop.getByTestId("documents").getByRole("button", { name: /Download INV/ }).click();
    expect((await dl2).suggestedFilename()).toMatch(/\.pdf$/);
    await shop.getByTestId("return-items").click();
    const rd = shop.getByTestId("return-dialog");
    await rd.getByRole("button", { name: "Increase quantity" }).click();
    await rd.getByLabel("Reason").selectOption("damaged");
    await rd.getByLabel(/Details/).fill("Pack was torn");
    await rd.getByTestId("submit-return").click();
    await expect(shop.getByRole("region", { name: /Notifications/ }).getByText(/Return RET\/.* requested/)).toBeVisible();
    await expect(shop.getByTestId("order-returns")).toContainText("Requested");
    await expect(shop.getByTestId("order-returns")).toContainText("₹300.00");
    await expect(shop.getByTestId("return-items")).toHaveCount(0);                     // one open return at a time

    // ---- staff: approve → receive → refund (UPI)
    await page.goto("/admin/returns");
    await page.getByRole("row", { name: new RegExp(order.order_number) }).click();
    await expect(page.getByTestId("return-amount")).toHaveText("₹300.00");
    await page.getByTestId("approve-return").click();
    await expect(page.getByText("Return approved")).toBeVisible();
    await page.getByRole("radio", { name: "Resaleable" }).click();
    await page.getByTestId("receive-return").click();
    await expect(page.getByText("Items received")).toBeVisible();
    await expect(page.getByTestId("refund-return")).toBeDisabled();                    // UPI needs a reference
    await page.getByLabel("Reference").fill(`UPI${id}`);
    await page.getByTestId("refund-return").click();
    await expect(page.getByText("Refunded and credit note issued")).toBeVisible();
    await expect(page.getByRole("button", { name: /^CN\// })).toBeVisible();

    // ---- customer sees the refund and the credit note
    await shop.goto("/account/returns");
    await expect(shop.getByTestId("returns-list")).toContainText("Refunded");
    await shop.goto("/account/invoices");
    const table = shop.getByRole("table", { name: "Invoices and credit notes" });
    await expect(table).toContainText("Credit note");
    await expect(table).toContainText("− ₹300.00");
    await ctx.close();
  });

  test("delivery methods and PIN codes at checkout and on the product page", async ({ page }) => {
    test.setTimeout(120_000);
    const id = uid();
    const api = await apiAs(SUPER_ADMIN);
    const p = await product(api, id, "200.00");
    await api.post("/admin/shipping/methods", { name: `E2E Express ${id}`, charge: "99.00", days_min: 1, days_max: 1, cod_allowed: false, sort_order: 50 });

    await page.goto(`/product/${p.slug}`);
    const box = page.getByTestId("delivery-check");
    await box.getByLabel("Deliver to").fill("560001");
    await box.getByRole("button", { name: "Check" }).click();
    await expect(box.getByRole("status")).toContainText(/Delivery in \d/);

    const c = uniqueCustomer();
    await registerCustomer(page, c);
    await dismissPopup(page);
    const cust = await apiAs(c);
    await cust.post("/account/addresses", ADDR);
    await cust.put("/cart/items", { variant_id: p.variants[0].id, quantity: "1" });
    await page.goto("/checkout");
    await expect(visible(page, "delivery-estimate")).toContainText(/Delivery in/);
    const before = await visible(page, "grand-total").textContent();
    await visible(page, `method-e2e_express_${id.toLowerCase()}`).click();
    await expect(visible(page, "delivery-estimate")).toHaveText(/Delivery in 1 day/);
    await expect(visible(page, "grand-total")).not.toHaveText(before);
    await expect(visible(page, "pay-cod")).toContainText(`Not available with E2E Express ${id}`);
    await visible(page, "pay-cod").click();
    await expect(visible(page, "place-order")).toBeDisabled();
    await visible(page, "pay-online").click();
    await expect(visible(page, "place-order")).toBeEnabled();
  });
});
