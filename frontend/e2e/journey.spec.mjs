import { expect, test } from "@playwright/test";
import { SUPER_ADMIN, apiAs, signIn, uniqueCustomer } from "./helpers.mjs";

/**
 * The spec's end-to-end test, step for step, through the browser:
 * Admin creates product → Admin creates membership plan → Customer registers → Customer logs in → Membership popup appears →
 * Customer purchases membership → Customer adds products to cart → Membership discount is applied → Customer applies voucher →
 * GST is calculated → Customer completes payment → Order is created → Stock is reduced → Invoice is generated →
 * Admin views the order → Admin views sales and reports.
 *
 * Figures: ₹500 incl. 5 % GST × 2 = ₹1,000 → member 10 % −₹100 → voucher 5 % −₹45 → ₹855.00 payable (free delivery);
 * GST inside ₹855 = ₹40.71 → CGST ₹20.36 + SGST ₹20.35 (Karnataka address, Karnataka store).
 */
const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toUpperCase();
const cleanup = [];
test.afterAll(async () => {
  const api = await apiAs(SUPER_ADMIN);
  for (const fn of cleanup) await fn(api);                 // fail loudly: a plan left active would put its popup over later specs
});
const visible = (page, id) => page.getByTestId(id).filter({ visible: true });

test("spec end-to-end: product → plan → register → login → popup → membership → cart → member discount → voucher → GST → payment → order → stock → invoice → admin order → reports",
  async ({ page, browser }) => {
    test.setTimeout(240_000);
    const id = uid();
    const api = await apiAs(SUPER_ADMIN);
    const cat = await api.post("/admin/categories", { name: `Journey ${id}`, default_gst_rate: "5", default_hsn: "0405" });
    const partner = await api.post("/admin/shipping/partners", { name: `E2E Journey Courier ${id}`, tracking_url: "https://track.example.com/{tracking}" });
    cleanup.push((a) => a.put(`/admin/shipping/partners/${partner.id}`, { name: partner.name, tracking_url: partner.tracking_url, is_active: false }));
    const voucherBody = { code: `E2EJOURNEY${id}`, discount_type: "percentage", discount_value: "5", combinable_with_membership: true };
    const voucher = await api.post("/admin/coupons", voucherBody);
    cleanup.push((a) => a.put(`/admin/coupons/${voucher.id}`, { ...voucherBody, is_active: false }));

    // 1. Admin creates product
    await signIn(page, SUPER_ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await page.getByRole("link", { name: "Products", exact: true }).click();
    await page.getByRole("link", { name: "Add product" }).first().click();
    const form = page.getByRole("form", { name: "Product form" });
    await form.getByLabel("Product name").fill(`Journey Ghee ${id}`);
    await form.getByLabel("Category", { exact: true }).selectOption({ label: `Journey ${id}` });
    await expect(form.getByLabel("GST rate")).toHaveValue("5");
    await form.getByLabel("SKU").fill(`JRN-${id}`);
    await form.getByLabel("MRP (₹)").fill("600");
    await form.getByLabel("Sale value (₹)").fill("500");
    await form.getByLabel("Purchase cost (₹)").fill("380");
    await form.getByLabel("Opening stock (pcs)").fill("20");
    await expect(form.getByTestId("price-preview").getByTestId("customer-pays")).toHaveText("₹500.00");
    await form.getByLabel("Status").selectOption("active");
    await form.getByRole("button", { name: "Create product" }).click();
    await expect(page.getByText("Product created")).toBeVisible();
    await expect(page.getByText("In stock · 20 pcs")).toBeVisible();
    const productUrl = page.url();

    // 2. Admin creates membership plan
    await page.getByRole("navigation", { name: "Dashboard" }).first().getByRole("link", { name: "Membership plans" }).click();
    await page.getByRole("link", { name: "New plan" }).first().click();
    const plan = page.getByRole("form", { name: "Plan details" });
    await plan.getByLabel("Plan name").fill(`E2E Journey ${id}`);
    await plan.getByLabel("Fee incl. GST (₹)").fill("299");
    await plan.getByLabel("Duration (days)").fill("365");
    await plan.getByLabel("Rank").fill("1");
    await plan.getByLabel("Discount (%)").fill("10");
    await plan.getByRole("button", { name: "Create plan" }).click();
    await expect(page.getByText(`Plan E2E Journey ${id} created`)).toBeVisible();
    await expect(page).toHaveURL(/\/admin\/memberships\/plans\/\d+/);
    const planId = Number(page.url().match(/\/plans\/(\d+)/)[1]);
    cleanup.push((a) => a.patch(`/admin/memberships/plans/${planId}`, { status: "inactive" }));

    // 3. Customer registers, 4. logs in
    const ctx = await browser.newContext({ acceptDownloads: true });
    const shop = await ctx.newPage();
    const c = uniqueCustomer();
    await shop.goto("/register");
    await shop.getByLabel("Full name").fill(c.name);
    await shop.getByLabel("Email").fill(c.email);
    await shop.getByLabel("Mobile number (optional)").fill(c.phone);
    await shop.getByLabel("Password", { exact: true }).fill(c.password);
    await shop.getByLabel("Confirm password").fill(c.password);
    await shop.getByRole("button", { name: "Create account" }).click();
    await expect(shop).toHaveURL(/\/account$/);
    const first = shop.getByTestId("membership-popup");
    if (await first.waitFor({ state: "visible", timeout: 4_000 }).then(() => true).catch(() => false)) {
      await first.getByRole("button", { name: "Not now" }).click();
    }
    await shop.getByRole("button", { name: "Sign out" }).click();
    await expect(shop).toHaveURL(/\/login/);
    await shop.getByLabel("Email").fill(c.email);
    await shop.getByLabel("Password", { exact: true }).fill(c.password);
    await shop.getByRole("button", { name: "Sign in" }).click();
    await expect(shop).toHaveURL(/\/account$/);

    // 5. Membership popup appears (new sign-in) and offers the plan
    const popup = shop.getByTestId("membership-popup");
    await expect(popup).toBeVisible();
    await expect(popup).toHaveAttribute("data-mode", "promo");
    await popup.getByRole("link", { name: "View membership plans" }).click();
    await expect(shop).toHaveURL(/\/account\/membership$/);

    // 6. Customer purchases membership (online)
    await shop.getByRole("article", { name: `E2E Journey ${id} plan` }).getByRole("button", { name: `Join E2E Journey ${id}` }).click();
    await shop.getByRole("alertdialog").getByRole("button", { name: "Request membership" }).click();
    await visible(shop, "pay-membership").click();
    const gw = visible(shop, "test-gateway");
    await expect(gw).toContainText("₹299.00");
    await gw.getByTestId("test-pay").click();
    await expect(shop.getByText(/membership is active|Payment received/i).first()).toBeVisible();
    await expect(visible(shop, "pending-membership")).toHaveCount(0);

    // 7. Customer adds products to cart
    await shop.goto(`/search?q=${encodeURIComponent(`Journey Ghee ${id}`)}`);           // a fresh page load
    const memberPopup = shop.getByTestId("membership-popup");                             // shown once in "member" mode
    await expect(memberPopup).toHaveAttribute("data-mode", "member");
    await memberPopup.getByRole("button", { name: "Not now" }).click();
    await expect(visible(shop, "member-price")).toHaveText(`Your E2E Journey ${id} price ₹450.00`);   // own price, not the guest offer
    await shop.getByRole("link", { name: new RegExp(`Journey Ghee ${id}`) }).first().click();
    await expect(visible(shop, "member-price")).toContainText("₹450.00");
    await shop.getByRole("button", { name: "Increase quantity" }).click();
    await visible(shop, "add-to-cart").click();
    await expect(visible(shop, "header-cart")).toHaveAccessibleName("Cart (2)");
    await shop.goto("/cart");

    // 8. Membership discount is applied
    await expect(visible(shop, "total-membership")).toContainText("₹100.00");
    // 9. Customer applies voucher
    await shop.getByLabel("Have a voucher?").fill(`E2EJOURNEY${id}`);
    await shop.getByRole("button", { name: "Apply" }).click();
    await expect(visible(shop, "applied-voucher")).toHaveText(`E2EJOURNEY${id}`);
    await expect(visible(shop, "total-voucher")).toContainText("₹45.00");
    await expect(visible(shop, "grand-total")).toContainText("₹855.00");
    await visible(shop, "go-checkout").click();

    // 10. GST is calculated (for the delivery address)
    await expect(shop).toHaveURL(/\/checkout$/);
    await shop.getByLabel("Full name").fill(c.name);
    await shop.getByLabel("Mobile number").fill("9812345678");
    await shop.getByLabel("House / flat, street").fill("4 Lake View Road");
    await shop.getByLabel("City").fill("Bengaluru");
    await shop.getByLabel("PIN code").fill("560034");
    await shop.getByLabel("State").selectOption("29");
    await shop.getByRole("button", { name: "Save and use this address" }).click();
    await visible(shop, "pay-online").click();
    await expect(visible(shop, "total-cgst")).toContainText("₹20.36");
    await expect(visible(shop, "total-sgst")).toContainText("₹20.35");
    await expect(visible(shop, "grand-total")).toContainText("₹855.00");

    // 11. Customer completes payment, 12. order is created
    await visible(shop, "place-order").click();
    await expect(gw).toContainText("₹855.00");
    await gw.getByTestId("test-pay").click();
    await expect(shop.getByText("Thank you! Your order is confirmed.")).toBeVisible();
    await expect(shop.getByText(/₹855\.00 paid/)).toBeVisible();
    await shop.getByRole("link", { name: "View order" }).click();
    await expect(shop).toHaveURL(/\/account\/orders\/\d+$/);
    await expect(shop.getByRole("heading", { level: 1 })).toContainText("Confirmed");
    const orderId = Number(shop.url().split("/").pop());
    const order = await (await apiAs(c)).get(`/orders/${orderId}`);
    expect([order.grand_total, order.membership_discount, order.voucher_discount, order.cgst, order.sgst]).toEqual(["855.00", "100.00", "45.00", "20.36", "20.35"]);

    // 13. Stock is reduced
    await page.goto(productUrl);
    await expect(page.getByText("In stock · 18 pcs")).toBeVisible();

    // 14. Invoice is generated (at dispatch) — 15. Admin views the order
    await page.goto(`/admin/orders/${orderId}`);
    await expect(page.getByRole("heading", { level: 1 })).toContainText(order.order_number);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Paid");
    await expect(page.getByText(`E2EJOURNEY${id}`).first()).toBeVisible();
    await page.getByTestId("to-processing").click();
    await page.getByTestId("to-packed").click();
    await page.getByLabel("Delivery partner").selectOption({ label: partner.name });
    await page.getByLabel("Tracking / AWB number").fill(`AWB${id}`);
    await page.getByTestId("ship-order").click();
    await expect(page.getByTestId("documents")).toContainText("Tax invoice");
    const dl = page.waitForEvent("download");
    await page.getByTestId("documents").getByRole("button", { name: /Download INV/ }).click();
    expect((await dl).suggestedFilename()).toMatch(/^INV-\d{4}-\d{2}-\d+\.pdf$/);
    // the customer has it too
    await shop.goto("/account/invoices");
    await expect(shop.getByText(/INV\/\d{4}-\d{2}\/\d+/).first()).toBeVisible();

    // 16. Admin views sales and reports
    await page.goto("/admin");
    await expect(visible(page, "dashboard-stats")).toBeVisible();
    await expect(visible(page, "stat-today_sales")).not.toHaveText("₹0.00");
    await page.goto("/admin/reports?r=products&range=today");
    const row = page.getByRole("row", { name: new RegExp(`Journey Ghee ${id}`) });
    await expect(row).toContainText("₹855.00");                          // net sales
    await expect(row).toContainText("₹760.00");                          // cost 2 × ₹380
    await page.goto("/admin/reports?r=memberships&range=today");
    await expect(page.getByRole("row", { name: new RegExp(`E2E Journey ${id}`) })).toContainText("₹299.00");
    await page.goto("/admin/reports?r=vouchers&range=today");
    await expect(page.getByRole("row", { name: new RegExp(`E2EJOURNEY${id}`) })).toContainText("₹45.00");
    await ctx.close();
  });
