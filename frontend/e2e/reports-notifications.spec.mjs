import { expect, test } from "@playwright/test";
import { ADMIN, SUPER_ADMIN, apiAs, signIn, uniqueCustomer } from "./helpers.mjs";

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

async function product(api, id) {
  const cat = await api.post("/admin/categories", { name: `Snacks ${id}` });
  return api.post("/admin/products", {
    name: `Masala Peanuts ${id}`, category_id: cat.id, hsn_code: "2008", gst_rate: "5", price_includes_gst: true, unit: "pcs", status: "active",
    variants: [{ sku: `PNT-${id}`, sale_value: "105.00", mrp: "120.00", opening_stock: "50", purchase_cost: "70.00" }],
  });
}

async function codOrder(customer, variantId, qty) {
  await customer.put("/cart/items", { variant_id: variantId, quantity: qty });
  const addr = (await customer.get("/account/addresses"))[0].id;
  const q = await customer.get(`/cart?address_id=${addr}`);
  return customer.post("/orders", { payment_method: "cod", address_id: addr, expected_total: q.quote.totals.grand_total });
}

test.describe("Phase 10 · Notifications, reports & dashboard", () => {
  test("customer: opts in at sign-up → welcome + order notifications → bell count → mark read → change preferences", async ({ page }) => {
    test.setTimeout(120_000);
    const id = uid();
    const api = await apiAs(SUPER_ADMIN);
    const p = await product(api, id);
    const c = uniqueCustomer();
    await page.goto("/register");
    await page.getByLabel("Full name").fill(c.name);
    await page.getByLabel("Email").fill(c.email);
    await page.getByLabel("Mobile number (optional)").fill(c.phone);
    await page.getByLabel("Password", { exact: true }).fill(c.password);
    await page.getByLabel("Confirm password").fill(c.password);
    await page.getByLabel(/Send me offers/).check();
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/account$/);
    await dismissPopup(page);
    await expect(visible(page, "account-bell")).toHaveAccessibleName("Notifications (1 unread)");

    const cust = await apiAs(c);
    await cust.post("/account/addresses", ADDR);
    const order = await codOrder(cust, p.variants[0].id, "2");

    await page.getByRole("link", { name: "Notifications", exact: true }).click();
    await expect(page).toHaveURL(/\/account\/notifications$/);
    const list = visible(page, "notification-list");
    await expect(list).toContainText(`Order ${order.order_number} confirmed`);
    await expect(list).toContainText("Welcome to");
    await expect(visible(page, "account-bell")).toHaveAccessibleName("Notifications (2 unread)");
    // preferences reflect the sign-up choice and can be changed
    await expect(page.getByLabel("Offers by email")).toBeChecked();
    await expect(page.getByLabel("Offers by SMS")).toBeChecked();
    await page.getByLabel("Offers by SMS").click();
    await expect(page.getByText("You won't receive offers")).toBeVisible();
    expect((await cust.get("/account/preferences")).marketing_sms).toBe(false);
    // open one: marked read and taken to the order
    await list.getByRole("button", { name: new RegExp(`Order ${order.order_number} confirmed`) }).click();
    await expect(page).toHaveURL(new RegExp(`/account/orders/${order.id}$`));
    await expect(visible(page, "account-bell")).toHaveAccessibleName("Notifications (1 unread)");
    await page.goto("/account/notifications");
    await visible(page, "read-all").click();
    await expect(visible(page, "account-bell")).toHaveAccessibleName("Notifications");
    await expect(visible(page, "notification-item").first()).toHaveAttribute("data-read", "true");
    // the store header shows the bell too
    await page.goto("/shop");
    await expect(page.getByTestId("header-bell")).toBeVisible();
  });

  test("staff: edit a message template, send an offer that reaches the customer, delivery log", async ({ page }) => {
    test.setTimeout(120_000);
    const api = await apiAs(SUPER_ADMIN);
    const c = uniqueCustomer();
    const reg = await fetch(`${process.env.E2E_API_URL || "http://localhost:8000/api/v1"}/auth/register`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ full_name: c.name, email: c.email, phone: c.phone, password: c.password, marketing_opt_in: true }) });
    expect(reg.status).toBe(201);
    const original = (await api.get("/admin/notifications/templates")).find((t) => t.event === "order_shipped" && t.channel === "email");
    try {
      await signIn(page, SUPER_ADMIN);
      await expect(page).toHaveURL(/\/admin$/);
      await page.getByRole("link", { name: "Notifications & offers" }).click();
      await expect(page.getByRole("table", { name: "Message templates" })).toBeVisible();
      await page.getByRole("button", { name: "Edit Order shipped Email" }).click();
      const dlg = page.getByRole("dialog");
      await dlg.getByLabel("Subject").fill("Order {order_number} shipped via {courier}");
      await dlg.getByRole("button", { name: "Save" }).click();
      await expect(dlg.getByRole("alert")).toContainText("{courier}");                   // unknown placeholder is rejected
      await dlg.getByLabel("Subject").fill("{name}, order {order_number} is on its way");
      await dlg.getByRole("button", { name: "Save" }).click();
      await expect(dlg).toBeHidden();
      await expect(page.getByTestId("tpl-row-order_shipped")).toContainText("{name}, order {order_number} is on its way");
      await page.getByRole("button", { name: "Send test Order shipped Email" }).click();
      await expect(page.getByText(/Test email (sent|queued) to superadmin@example.com/)).toBeVisible();

      // ---- promotional offer, in-app only
      const title = `Weekend offer ${uid()}`;
      await page.getByRole("tab", { name: "Promotional offers" }).click();
      await page.getByLabel("Headline").fill(title);
      await page.getByLabel("Message").fill("10% off snacks this weekend.");
      await expect(page.getByTestId("reach-in_app")).toContainText("customers");
      await page.getByTestId("send-offer").click();
      await page.getByRole("alertdialog").getByRole("button", { name: "Send offer" }).click();
      await expect(page.getByText(/Offer sent: \d+ in-app, 0 email, 0 SMS/)).toBeVisible();
      await expect(page.getByRole("table", { name: "Offers sent" })).toContainText(title);

      // ---- delivery log
      await page.getByRole("tab", { name: "Delivery log" }).click();
      await page.getByTestId("dispatch-now").click();
      await expect(page.getByText(/\d+ sent/)).toBeVisible();
      await page.getByLabel("Recipient, subject or event").fill(c.email);
      await expect(page.getByRole("table", { name: "Delivery log" })).toContainText("Registration (welcome)");

      // ---- the customer sees the offer
      const cust = await apiAs(c);
      const mine = await cust.get("/account/notifications");
      expect(mine.items.map((n) => n.title)).toContain(title);
    } finally {
      await api.put(`/admin/notifications/templates/${original.id}`, { subject: original.subject, body: original.body, is_active: original.is_active,
        provider_template_id: original.provider_template_id });
    }
  });

  test("staff: dashboard stats and charts, sales & GST reports, exports; admin without profit access can't see P&L", async ({ page, browser }) => {
    test.setTimeout(150_000);
    const id = uid();
    const api = await apiAs(SUPER_ADMIN);
    const p = await product(api, id);
    const c = uniqueCustomer();
    await fetch(`${process.env.E2E_API_URL || "http://localhost:8000/api/v1"}/auth/register`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ full_name: c.name, email: c.email, phone: c.phone, password: c.password }) });
    const cust = await apiAs(c);
    await cust.post("/account/addresses", ADDR);
    await codOrder(cust, p.variants[0].id, "8");                                   // 8 × ₹105 = ₹840 incl. 5 % GST

    await signIn(page, SUPER_ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    const stats = visible(page, "dashboard-stats");
    await expect(stats).toBeVisible();
    for (const label of ["Total sales", "Today's sales", "This month", "Total orders", "Pending orders", "Customers", "Active members",
      "Membership revenue", "Products", "Low / out of stock", "Total purchases", "GST collected", "Total discounts", "Estimated gross profit"]) {
      await expect(stats.getByText(label, { exact: true })).toBeVisible();
    }
    await expect(visible(page, "sales-chart")).toBeVisible();
    await expect(visible(page, "top-products").locator("li").first()).toBeVisible();   // ranking depends on earlier runs' data

    // ---- product-wise report shows the new product with cost and profit (super admin)
    await page.getByRole("link", { name: "Reports", exact: true }).click();
    await expect(page.getByTestId("report-title")).toHaveText("Sales");
    await expect(visible(page, "report-summary")).toContainText("Net sales");
    await page.getByRole("button", { name: "Monthly" }).click();
    await expect(page.getByRole("table").first().locator("thead")).toContainText("Month");
    await page.getByRole("navigation", { name: "Reports" }).getByRole("button", { name: "Product-wise sales" }).click();
    await page.getByLabel("Period").selectOption("today");
    const prow = page.getByRole("row", { name: new RegExp(`Masala Peanuts ${id}`) });
    await expect(prow).toContainText("₹840.00");                                   // net sales
    await expect(prow).toContainText("₹560.00");                                   // 8 × ₹70 cost
    await expect(prow).toContainText("₹240.00");                                   // ₹800 taxable − ₹560

    // ---- exports
    const [csv] = await Promise.all([page.waitForEvent("download"), visible(page, "export-csv").click()]);
    expect(csv.suggestedFilename()).toMatch(/^products-report_\d{4}-\d\d-\d\d_to_\d{4}-\d\d-\d\d\.csv$/);
    const csvText = (await (await csv.createReadStream()).toArray()).join("");
    expect(csvText).toContain(`Masala Peanuts ${id}`);
    const [xlsx] = await Promise.all([page.waitForEvent("download"), visible(page, "export-xlsx").click()]);
    expect(xlsx.suggestedFilename()).toMatch(/\.xlsx$/);
    await page.getByRole("navigation", { name: "Reports" }).getByRole("button", { name: "GST" }).click();
    await expect(page.getByRole("heading", { name: "Rate-wise (outward, net of credit notes)" })).toBeVisible();
    const [pdf] = await Promise.all([page.waitForEvent("download"), visible(page, "export-pdf").click()]);
    expect(pdf.suggestedFilename()).toMatch(/^gst-report_.*\.pdf$/);

    // ---- an Admin without "reports.profit"
    const role = (await api.get("/admin/roles")).find((r) => r.code === "admin");
    const before = role.permissions.map((x) => x.code ?? x);
    const ctx = await browser.newContext();
    try {
      await api.put(`/admin/roles/${role.id}/permissions`,
        { permission_codes: [...new Set([...before.filter((x) => x !== "reports.profit"), "reports.view", "orders.manage", "products.manage"])] });
      const adm = await ctx.newPage();
      await signIn(adm, ADMIN);
      await expect(adm).toHaveURL(/\/admin$/);
      const s2 = visible(adm, "dashboard-stats");
      await expect(s2).toBeVisible();
      await expect(s2.getByText("Total sales", { exact: true })).toBeVisible();
      await expect(s2.getByText("Estimated gross profit")).toHaveCount(0);
      await expect(s2.getByText("Total purchases")).toHaveCount(0);
      await adm.goto("/admin/reports?r=products");
      const nav = adm.getByRole("navigation", { name: "Reports" });
      await expect(nav.getByRole("button", { name: "Product-wise sales" })).toBeVisible();
      await expect(nav.getByRole("button", { name: "Profit & loss" })).toHaveCount(0);
      await expect(nav.getByRole("button", { name: "Purchases" })).toHaveCount(0);
      await expect(adm.getByText("cost and profit hidden for your role")).toBeVisible();
      await expect(adm.getByRole("columnheader", { name: "Gross profit" })).toHaveCount(0);
      await adm.goto("/admin/reports?r=pnl");
      await expect(adm.getByText("This report isn't available to your role.")).toBeVisible();
    } finally {
      await api.put(`/admin/roles/${role.id}/permissions`, { permission_codes: before });
      await ctx.close();
    }
  });
});
