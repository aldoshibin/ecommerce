import { expect, test } from "@playwright/test";
import { SUPER_ADMIN, signIn } from "./helpers.mjs";

/** A fresh, valid Karnataka GSTIN for every run (GSTINs are unique per supplier). */
function freshGstin() {
  const A = "ABCDEFGHIJKLMNOPQRSTUVWXYZ", C = "0123456789" + A;
  const pick = (set, n) => Array.from({ length: n }, () => set[Math.floor(Math.random() * set.length)]).join("");
  const body = `29${pick(A, 5)}${pick("0123456789", 4)}${pick(A, 1)}1Z`;
  let total = 0;
  for (let i = 0; i < 14; i++) { const v = C.indexOf(body[i]) * (i % 2 ? 2 : 1); total += Math.floor(v / 36) + (v % 36); }
  return body + C[(36 - (total % 36)) % 36];
}

test.describe("Custom roles", () => {
  test("super admin creates a Purchase role, gives it to new staff, who can buy stock but see nothing else", async ({ page, browser }) => {
    test.setTimeout(120_000);
    const id = Date.now().toString(36).slice(-6);
    const roleName = `Purchase ${id}`;
    const buyer = { email: `buyer.${id}@example.com`, password: "Buyer-pass-123" };

    await signIn(page, SUPER_ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await page.goto("/admin/roles");
    await page.getByRole("button", { name: "New role" }).click();
    await page.getByLabel("Role name").fill(roleName);
    await page.getByLabel("Start from").selectOption("purchase");
    await page.getByRole("button", { name: "Create role" }).click();
    await expect(page.getByText(`Role “${roleName}” created`)).toBeVisible();
    await expect(page.getByRole("checkbox", { name: /Manage suppliers, purchase orders/ })).toBeChecked();
    await expect(page.getByRole("checkbox", { name: "View and update orders" })).not.toBeChecked();

    await page.goto("/admin/staff");
    await page.getByRole("button", { name: /Add staff/ }).click();
    const dlg = page.getByRole("dialog");
    await dlg.locator("#staff_full_name").fill("Ravi Buyer");
    await dlg.locator("#staff_email").fill(buyer.email);
    await dlg.locator("#staff_role").selectOption({ label: roleName });
    await dlg.locator("#staff_password").fill(buyer.password);
    await dlg.getByRole("button", { name: /Add staff member|Add|Save/ }).last().click();
    await expect(page.getByText("Staff member added")).toBeVisible();

    // the buyer lands in the admin panel with only their menu
    const ctx = await browser.newContext();
    const p = await ctx.newPage();
    const refused = [];
    p.on("response", (r) => { if (r.url().includes("/api/v1/admin") && r.status() === 403) refused.push(r.url()); });
    await signIn(p, buyer);
    await expect(p).toHaveURL(/\/admin$/);
    await expect(p.getByText(roleName).first()).toBeVisible();                          // role name under their name
    await expect(p.getByText(`What the ${roleName} role can do`)).toBeVisible();
    for (const empty of ["Storefront", "Sales", "Administration"]) await expect(p.locator("aside").getByText(empty, { exact: true })).toHaveCount(0);
    await p.waitForTimeout(600);
    await p.screenshot({ path: "/home/claude/rolecheck/5-buyer-dashboard-fixed.png" });
    const nav = p.locator("aside");
    for (const name of ["Products", "Inventory", "Purchase orders", "Suppliers"]) await expect(nav.getByRole("link", { name, exact: true })).toBeVisible();
    for (const name of ["Orders", "Customers", "Settings", "Reports", "Staff"]) await expect(nav.getByRole("link", { name, exact: true })).toHaveCount(0);

    // supplier form: precise GSTIN message, then saved with the corrected number (typed in lower case)
    await p.goto("/admin/suppliers");
    await p.getByRole("button", { name: /Add supplier/ }).click();
    const sup = p.getByRole("dialog");
    await sup.getByLabel("Supplier name").fill(`E2E Grains ${id}`);
    await sup.getByLabel("GSTIN").fill("29ABCDE1234F1ff");
    await sup.getByRole("button", { name: /Add supplier|Save/ }).last().click();
    await expect(sup.getByText("The 14th character of a GSTIN is always Z (you have F)")).toBeVisible();
    const gstin = freshGstin();
    await sup.getByLabel("GSTIN").fill(gstin.toLowerCase());
    await expect(sup.getByLabel("State")).toHaveValue("29");
    await sup.getByRole("button", { name: /Add supplier|Save/ }).last().click();
    await expect(p.getByText(`E2E Grains ${id}`)).toBeVisible();
    await expect(p.getByText(gstin).first()).toBeVisible();

    for (const path of ["/admin/products/new", "/admin/purchases/new", "/admin/inventory"]) {
      await p.goto(path);
      await expect(p.getByRole("heading", { level: 1 })).toBeVisible();
    }
    expect(refused, "a page in their menu asked for data the role can't see").toEqual([]);
    await p.goto("/admin/orders");                                                       // not theirs
    await expect(p.getByRole("link", { name: "Orders", exact: true })).toHaveCount(0);
    await expect(p.getByText(/don.t have (permission|access)|not allowed|no access/i).first()).toBeVisible();
    await ctx.close();
  });
});
