import { expect, test } from "@playwright/test";
import { ADMIN, SUPER_ADMIN, apiAs, registerCustomer, signIn, uniqueCustomer } from "./helpers.mjs";

const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toUpperCase();
const plans = [];
const coupons = [];

// Leave nothing active that could show up in other specs (global setup also deactivates E2E% vouchers).
test.afterAll(async () => {
  const api = await apiAs(SUPER_ADMIN);
  for (const id of plans) await api.patch(`/admin/memberships/plans/${id}`, { status: "inactive" }).catch(() => {});
  for (const c of coupons) await api.put(`/admin/coupons/${c.id}`, { ...c.body, is_active: false }).catch(() => {});
});

test.describe("Phase 6 · Vouchers & price engine", () => {
  test("voucher admin → price calculator (guest, member, voucher, stacking, IGST) → My coupons", async ({ page, browser }) => {
    test.setTimeout(120_000);
    const id = uid();
    const api = await apiAs(SUPER_ADMIN);
    const cat = await api.post("/admin/categories", { name: `Dairy ${id}` });
    await api.post("/admin/products", {
      name: `Ghee ${id}`, category_id: cat.id, hsn_code: "0405", gst_rate: "18", price_includes_gst: false, unit: "pcs", status: "active",
      variants: [{ sku: `GH-${id}`, sale_value: "1000", mrp: "1500", opening_stock: "10" }],
    });
    const gold = await api.post("/admin/memberships/plans", { name: `E2E Gold ${id}`, code: `E2E_GOLD_${id}`, fee: "999", duration_days: 365,
      discount_type: "percentage", discount_value: "10", rank: 2 });
    plans.push(gold.id);
    const soloBody = { code: `E2ESOLO${id}`, discount_type: "fixed", discount_value: "150", combinable_with_membership: false,
      show_to_customers: true, description: "Big saving, not with member prices" };
    coupons.push({ id: (await api.post("/admin/coupons", soloBody)).id, body: soloBody });

    // ---- customer signs up and becomes a Gold member (payment recorded by staff via API)
    const ctx = await browser.newContext();
    const shopper = await ctx.newPage();
    const c = uniqueCustomer();
    await registerCustomer(shopper, c);
    await shopper.getByTestId("membership-popup").getByRole("button", { name: "Not now" }).click();
    const cust = await apiAs(c);
    const m = await cust.post("/memberships/purchase", { plan_id: gold.id });
    await api.post(`/admin/memberships/members/${m.id}/activate`, { method: "cash", amount: m.amount_due });

    // ---- admin creates a voucher in the UI
    await signIn(page, SUPER_ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await page.getByRole("link", { name: "Vouchers" }).click();
    await page.getByRole("link", { name: "New voucher" }).click();
    const form = page.getByRole("form", { name: "Voucher details" });
    const code = `E2E${id}`;
    await form.getByLabel("Code").fill(code.toLowerCase());
    await form.getByLabel("Discount (%)").fill("120");
    await form.getByRole("button", { name: "Create voucher" }).click();
    await expect(form.getByText("More than 0 and at most 100")).toBeVisible();
    await form.getByLabel("Discount (%)").fill("10");
    await form.getByLabel("Expiry date").fill("2020-01-01");
    await form.getByLabel("Start date").fill("2020-02-01");
    await form.getByRole("button", { name: "Create voucher" }).click();
    await expect(form.getByText("On or after the start date")).toBeVisible();
    await form.getByLabel("Start date").fill("");
    await form.getByLabel("Expiry date").fill("");
    await form.getByLabel("Maximum discount (₹)").fill("500");
    await form.getByLabel("Description (shown to customers)").fill("Ten percent off everything");
    await form.getByLabel("List in “My coupons”").click();
    await form.getByRole("button", { name: "Create voucher" }).click();
    await expect(page.getByText(`Voucher ${code} created`)).toBeVisible();        // code saved upper-case
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Active");
    const couponId = Number(page.url().split("/").pop());
    coupons.push({ id: couponId, body: { code, discount_type: "percentage", discount_value: "10", max_discount: "500", show_to_customers: true } });

    // ---- price calculator: guest
    await page.getByRole("link", { name: "Price calculator" }).click();
    await page.getByRole("combobox", { name: "Add product", exact: true }).fill(`Ghee ${id}`);
    await page.getByRole("option", { name: new RegExp(`Ghee ${id}`) }).click();
    const total = page.getByTestId("grand-total");
    await expect(total).toContainText("₹1,180.00");                                  // 1000 + 18 % GST
    await expect(page.getByTestId("total-cgst")).toContainText("₹90.00");
    await expect(page.getByTestId("total-sgst")).toContainText("₹90.00");

    // as the member: 10 % member discount
    await page.getByLabel("Customer", { exact: true }).fill(c.email);
    await page.getByRole("list", { name: "Matching customers" }).getByRole("button").first().click();
    await expect(page.getByTestId("chosen-customer")).toContainText(c.name);
    await expect(page.getByTestId("membership-note")).toContainText("member discount: ₹100.00");
    await expect(total).toContainText("₹1,062.00");

    // stackable voucher on top: 900 − 10 % = 810 + 145.80 GST
    const voucher = page.getByRole("form", { name: "Voucher" });
    await voucher.getByLabel("Voucher code").fill(code.toLowerCase());
    await voucher.getByRole("button", { name: "Apply" }).click();
    await expect(page.getByTestId("voucher-note")).toHaveAttribute("data-status", "applied");
    await expect(total).toContainText("₹955.80");
    await expect(page.getByTestId("total-voucher")).toContainText("₹90.00");

    // non-stackable ₹150 voucher beats the ₹100 member discount → 850 + 153
    await voucher.getByRole("button", { name: "Remove" }).click();
    await voucher.getByLabel("Voucher code").fill(`E2ESOLO${id}`);
    await voucher.getByRole("button", { name: "Apply" }).click();
    await expect(page.getByTestId("membership-note")).toContainText("the voucher saves more");
    await expect(total).toContainText("₹1,003.00");

    // invalid code never changes the price; inter-state delivery switches to IGST
    await voucher.getByRole("button", { name: "Remove" }).click();
    await voucher.getByLabel("Voucher code").fill("NOPE-CODE");
    await voucher.getByRole("button", { name: "Apply" }).click();
    await expect(page.getByTestId("voucher-note")).toContainText("This voucher code isn't valid");
    await expect(total).toContainText("₹1,062.00");
    await page.getByLabel("Deliver to").selectOption("27");
    await expect(page.getByTestId("total-igst")).toContainText("₹162.00");
    await expect(page.getByTestId("total-cgst")).toHaveCount(0);
    await expect(total).toContainText("₹1,062.00");

    // ---- the voucher list shows both
    await page.goto("/admin/coupons");
    await page.getByLabel("Search code or description").fill(id);
    await expect(page.getByRole("row", { name: new RegExp(code) })).toContainText("10% off up to ₹500");
    await expect(page.getByRole("row", { name: new RegExp(`E2ESOLO${id}`) })).toContainText("No stacking");

    // ---- customer sees them under My coupons
    await shopper.goto("/account/coupons");
    const popup = shopper.getByTestId("membership-popup");          // first visit as a member shows the member popup once
    await expect(popup).toHaveAttribute("data-mode", "member");
    await popup.getByRole("button", { name: "Not now" }).click();
    const mine = shopper.getByRole("article", { name: `Voucher ${code}` });
    await expect(mine).toContainText("10% off up to ₹500");
    await expect(mine).toContainText("Ten percent off everything");
    await expect(shopper.getByRole("article", { name: `Voucher E2ESOLO${id}` })).toContainText("Not combined with member discount");
    await ctx.close();
  });

  test("an Admin with product rights only gets the calculator, not voucher management", async ({ page }) => {
    const api = await apiAs(SUPER_ADMIN);
    const role = (await api.get("/admin/roles")).find((r) => r.code === "admin");
    const before = role.permissions.map((p) => p.code ?? p);
    try {
      await api.put(`/admin/roles/${role.id}/permissions`, { permission_codes: ["products.manage"] });
      await signIn(page, ADMIN);
      await expect(page).toHaveURL(/\/admin$/);
      const nav = page.getByRole("navigation", { name: "Dashboard" }).first();
      await expect(nav.getByRole("link", { name: "Price calculator" })).toBeVisible();
      await expect(nav.getByRole("link", { name: "Vouchers" })).toHaveCount(0);
      await page.goto("/admin/coupons");
      await expect(page.getByText("You don't have access to this page")).toBeVisible();
    } finally {
      await api.put(`/admin/roles/${role.id}/permissions`, { permission_codes: before });
    }
  });
});
