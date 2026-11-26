import { expect, test } from "@playwright/test";
import { SUPER_ADMIN, apiAs, registerCustomer, signIn, uniqueCustomer } from "./helpers.mjs";

const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toUpperCase();
const created = [];

// Plans are left inactive afterwards so the popup doesn't appear in other specs
// (global setup also deactivates any E2E_ plans left behind by an interrupted run).
test.afterAll(async () => {
  const api = await apiAs(SUPER_ADMIN);
  for (const id of created) await api.patch(`/admin/memberships/plans/${id}`, { status: "inactive" }).catch(() => {});
});

test.describe("Phase 5 · Memberships", () => {
  test("plans & rules → member prices → popup → request → counter payment → upgrade → cancel with refund", async ({ page, browser }) => {
    test.setTimeout(120_000);
    const id = uid();
    const api = await apiAs(SUPER_ADMIN);
    const cat = await api.post("/admin/categories", { name: `Dairy ${id}` });
    const ghee = await api.post("/admin/products", {
      name: `Ghee ${id}`, category_id: cat.id, hsn_code: "0405", gst_rate: "18", price_includes_gst: false, unit: "pcs", status: "active",
      variants: [{ sku: `GH-${id}`, sale_value: "1000", mrp: "1500", opening_stock: "10" }],
    });

    // ---- admin creates Silver in the UI
    await signIn(page, SUPER_ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await page.getByRole("link", { name: "Membership plans" }).click();
    await page.getByRole("link", { name: "New plan" }).first().click();
    const form = page.getByRole("form", { name: "Plan details" });
    await form.getByLabel("Plan name").fill(`E2E Silver ${id}`);
    await form.getByLabel("Fee incl. GST (₹)").fill("499");
    await form.getByLabel("Duration (days)").fill("365");
    await form.getByLabel("Rank").fill("1");
    await form.getByLabel("Discount (%)").fill("105");
    await form.getByRole("button", { name: "Create plan" }).click();
    await expect(form.getByText("At most 100%")).toBeVisible();                   // client-side check
    await form.getByLabel("Discount (%)").fill("5");
    await form.getByLabel("Benefits (one per line, up to 10)").fill("Free delivery over ₹499\nEarly access to sales");
    await form.getByRole("button", { name: "Create plan" }).click();
    await expect(page.getByText(`Plan E2E Silver ${id} created`)).toBeVisible();
    await expect(page).toHaveURL(/\/admin\/memberships\/plans\/\d+$/);
    await expect(page.getByText("₹499.00 = ₹422.88 + ₹76.12 GST.")).toBeVisible(); // split computed by the API
    created.push(Number(page.url().split("/").pop()));

    // ---- Gold via API; product rule (member price ₹700) added in the UI
    const gold = await api.post("/admin/memberships/plans", { name: `E2E Gold ${id}`, fee: "999", duration_days: 365, discount_type: "percentage", discount_value: "10", rank: 2, is_recommended: true });
    created.push(gold.id);
    await page.goto(`/admin/memberships/plans/${gold.id}`);
    const rule = page.getByRole("form", { name: "Add product rule" });
    await rule.getByRole("combobox", { name: "Product for rule" }).fill(`Ghee ${id}`);
    await page.getByRole("option", { name: new RegExp(`Ghee ${id}`) }).click();
    await rule.getByLabel("Type").selectOption("price");
    await rule.getByLabel("₹").fill("1000");
    await rule.getByRole("button", { name: "Save rule" }).click();
    await expect(rule.getByRole("alert")).toContainText("below");                 // must be below the sale value
    await rule.getByLabel("₹").fill("700");
    await rule.getByRole("button", { name: "Save rule" }).click();
    await expect(page.getByText("Product rule saved")).toBeVisible();
    await expect(page.getByRole("table", { name: "Product rules" })).toContainText(`GH-${id}`);

    // ---- product editor shows what each plan's members pay (spec example: 1180 normal, 1121 at 5 %)
    await page.goto(`/admin/products/${ghee.id}`);
    const prices = page.getByRole("table", { name: "Member prices" });
    await expect(prices.getByRole("row", { name: new RegExp(`E2E Silver ${id}`) })).toContainText("₹1,121.00");
    await expect(prices.getByRole("row", { name: new RegExp(`E2E Gold ${id}`) })).toContainText("Product rule");
    await expect(prices.getByRole("row", { name: new RegExp(`E2E Gold ${id}`) })).toContainText("₹826.00");

    // ---- public plans page, signed out
    const anon = await browser.newContext();
    const pub = await anon.newPage();
    await pub.goto("/membership");
    const goldCard = pub.getByRole("article", { name: `E2E Gold ${id} plan` });
    await expect(goldCard).toContainText("Recommended");
    await expect(goldCard.getByRole("button", { name: "Sign in to join" })).toBeVisible();

    // ---- new customer: promo popup after sign-up, then request Silver
    const c = uniqueCustomer();
    await registerCustomer(pub, c);
    const popup = pub.getByTestId("membership-popup");
    await expect(popup).toBeVisible();
    await expect(popup).toHaveAttribute("data-mode", "promo");
    await expect(popup).toContainText(`E2E Silver ${id}`);
    await popup.getByRole("link", { name: "View membership plans" }).click();
    await expect(pub).toHaveURL(/\/account\/membership$/);
    await pub.reload();
    await expect(pub.getByRole("heading", { name: "Membership", exact: true })).toBeVisible();
    await expect(pub.getByTestId("membership-popup")).toHaveCount(0);           // once per sign-in
    await pub.getByRole("article", { name: `E2E Silver ${id} plan` }).getByRole("button", { name: `Join E2E Silver ${id}` }).click();
    const confirm = pub.getByRole("alertdialog");
    await expect(confirm).toContainText("₹499.00");
    await confirm.getByRole("button", { name: "Request membership" }).click();
    await expect(pub.getByText(/^Request MEM\/.+ created\. Pay ₹499\.00 at the counter/)).toBeVisible();
    const pending = pub.getByTestId("pending-membership");
    await expect(pending).toContainText("Awaiting payment");
    const number = (await pending.locator(".font-mono").first().textContent()).trim();

    // ---- staff record the counter payment
    await page.goto("/admin/memberships/members");
    await page.getByLabel("Search name, email, phone or number").fill(number);
    await page.getByRole("row", { name: new RegExp(number) }).click();
    const dlg = page.getByRole("dialog");
    await expect(dlg).toContainText("Awaiting payment");
    await dlg.getByLabel("Paid by").selectOption("upi");
    await dlg.getByRole("button", { name: "Activate membership" }).click();
    await expect(dlg.getByText("Required unless paid in cash")).toBeVisible();
    await dlg.getByLabel("UPI reference / UTR").fill(`UTR${id}`);
    await dlg.getByLabel("Amount received (₹)").fill("400");
    await dlg.getByRole("button", { name: "Activate membership" }).click();
    await expect(dlg.getByText("The amount due is ₹499.00")).toBeVisible();       // API rejects a short payment
    await dlg.getByLabel("Amount received (₹)").fill("499");
    await dlg.getByRole("button", { name: "Activate membership" }).click();
    await expect(page.getByText(`${number} is now active`)).toBeVisible();
    await expect(dlg).toContainText(`UTR${id}`);
    await dlg.getByRole("button", { name: "Close" }).last().click();

    // ---- customer is a member; Gold is offered as an upgrade with credit for unused Silver
    await pub.reload();
    // a new mode ("member") is shown once too
    await expect(pub.getByTestId("membership-popup")).toHaveAttribute("data-mode", "member");
    await expect(pub.getByTestId("membership-popup")).toContainText("Thanks for being a member");
    await pub.getByTestId("membership-popup").getByRole("button", { name: "Not now" }).click();
    await expect(pub.getByTestId("current-membership")).toContainText(`E2E Silver ${id}`);
    const goldOffer = pub.getByRole("article", { name: `E2E Gold ${id} plan` });
    await expect(goldOffer).toContainText("credit for the unused part");
    await goldOffer.getByRole("button", { name: `Upgrade E2E Gold ${id}` }).click();
    await expect(pub.getByRole("alertdialog")).toContainText("Credit from current plan");
    await pub.getByRole("alertdialog").getByRole("button", { name: "Request membership" }).click();
    await expect(pub.getByTestId("pending-membership")).toContainText("upgrade");

    const cust = await apiAs(c);
    const up = (await cust.get("/memberships/me")).pending;
    await api.post(`/admin/memberships/members/${up.id}/activate`, { method: "cash", amount: up.amount_due });
    await pub.reload();
    await expect(pub.getByTestId("current-membership")).toContainText(`E2E Gold ${id}`);
    await expect(pub.getByRole("table", { name: "Membership history" }).getByRole("row", { name: new RegExp(`E2E Silver ${id}`) })).toContainText("Upgraded");

    // ---- staff cancel Gold with a refund of the unused share
    await page.goto("/admin/memberships/members?status=current");
    await page.getByLabel("Search name, email, phone or number").fill(c.email);
    await page.getByRole("row", { name: new RegExp(`E2E Gold ${id}`) }).click();
    await dlg.getByRole("button", { name: "Cancel membership…" }).click();
    await dlg.getByLabel("Reason").fill("Moving to another city");
    await expect(dlg.getByLabel("Refund (₹)")).not.toHaveValue("");
    await dlg.getByLabel("Refunded by").selectOption("upi");
    await dlg.getByLabel("Refund reference").fill(`RF${id}`);
    await dlg.getByRole("button", { name: "Cancel membership", exact: true }).click();
    await expect(page.getByText(/cancelled · ₹[\d,.]+ refunded$/)).toBeVisible();
    await expect(dlg).toContainText("Moving to another city");
    await pub.reload();
    await expect(pub.getByText("You're not a member yet")).toBeVisible();
    await anon.close();
  });
});
