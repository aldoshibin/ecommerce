import { expect, test } from "@playwright/test";
import { SUPER_ADMIN, apiAs, signIn, uniqueCustomer } from "./helpers.mjs";

/** Phase 11: what users see when things are slow, fail, don't exist or expire — and that dialogs close without acting. */
const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toUpperCase();
const API = process.env.E2E_API_URL || "http://localhost:8000/api/v1";

async function staff(page) {
  await signIn(page, SUPER_ADMIN);
  await expect(page).toHaveURL(/\/admin$/);
}

test("loading skeletons while the API is slow, then the data", async ({ page }) => {
  await staff(page);
  let release;
  const gate = new Promise((r) => { release = r; });
  await page.route("**/api/v1/admin/products?**", async (route) => { await gate; await route.continue(); });
  await page.goto("/admin/products");
  await expect(page.locator('[data-slot="skeleton"]').first()).toBeVisible();          // placeholders while waiting
  await expect(page.getByRole("table", { name: "Products" }).getByRole("cell").filter({ hasText: "₹" })).toHaveCount(0);   // no product rows yet
  release();
  await expect(page.locator('[data-slot="skeleton"]')).toHaveCount(0);
  await expect(page.getByRole("table", { name: "Products" }).getByRole("cell").filter({ hasText: "₹" }).first()).toBeVisible();
});

test("a server error shows a clear message with Try again, which recovers", async ({ page }) => {
  await staff(page);
  let fail = true;
  await page.route("**/api/v1/admin/orders?**", (route) => (fail
    ? route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ detail: "Something went wrong on our side. Please try again.", code: "internal_error" }) })
    : route.continue()));
  await page.goto("/admin/orders");
  await expect(page.getByText("Something went wrong on our side. Please try again.")).toBeVisible();
  fail = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Something went wrong on our side. Please try again.")).toHaveCount(0);
  await expect(page.getByRole("table", { name: "Orders" })).toBeVisible();
});

test("no connection: the shop says so instead of showing an empty page", async ({ page }) => {
  await page.route(/\/api\/v1\/store\/products(\?|$)/, (route) => route.abort("internetdisconnected"));
  await page.goto("/shop");
  await expect(page.getByText("Cannot reach the server. Check your connection.")).toBeVisible();
});

test("validation errors from the server appear next to the right field", async ({ page }) => {
  await staff(page);
  await page.goto("/admin/suppliers");
  await page.getByRole("button", { name: /Add supplier/ }).first().click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("Supplier name").fill("Bad GSTIN Traders");
  await dlg.getByLabel("State").selectOption("29");
  await dlg.getByLabel("GSTIN").fill("29AAAAA0000A1Z9");                               // fails the check digit (server-side)
  await dlg.getByRole("button", { name: "Add supplier" }).click();
  await expect(dlg.getByText(/check digit/i)).toBeVisible();
  await expect(dlg).toBeVisible();                                                     // stays open so it can be fixed
});

test("dialogs: Escape and Cancel close without doing anything", async ({ page }) => {
  const id = uid();
  const api = await apiAs(SUPER_ADMIN);
  const brand = await api.post("/admin/brands", { name: `Keep Me ${id}` });
  await staff(page);
  await page.goto("/admin/brands");
  await page.getByRole("button", { name: "Add brand" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByLabel(/Search/).first().fill(`Keep Me ${id}`);
  await page.getByRole("button", { name: `Delete ${brand.name}` }).click();
  const confirm = page.getByRole("alertdialog");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "Cancel" }).click();
  await expect(confirm).toHaveCount(0);
  await expect(page.getByText(`Keep Me ${id}`).first()).toBeVisible();
  expect((await api.get(`/admin/brands?q=${encodeURIComponent(brand.name)}`)).items.map((b) => b.id)).toContain(brand.id);
});

test("pages that don't exist", async ({ page }) => {
  const r = await page.goto("/no-such-page");
  expect(r.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "We couldn't find that page" })).toBeVisible();
  await page.getByRole("link", { name: "Go to the shop" }).click();
  await expect(page).toHaveURL(/\/shop$/);
  await page.goto("/product/this-product-does-not-exist");
  await expect(page.getByText("Product not found")).toBeVisible();
});

test("a session ended elsewhere sends the customer back to sign in", async ({ page }) => {
  const c = uniqueCustomer();
  await fetch(`${API}/auth/register`, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ full_name: c.name, email: c.email, password: c.password }) });
  await signIn(page, c);
  await expect(page).toHaveURL(/\/account$/);
  const other = await apiAs(c);
  await other.post("/auth/logout-all");                                                // e.g. "sign out everywhere" from another device
  // the next thing the page asks the API for is refused, the refresh is refused too, and the customer lands on sign-in
  // (the app may notice on its own first — e.g. the unread-count check — so either way is fine)
  await page.getByRole("link", { name: "My orders" }).first().click({ timeout: 5_000 }).catch(() => {});
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/account/orders");                                                  // a fresh load can't get back in either
  await expect(page).toHaveURL(/\/login/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

test("guests are sent to sign in from private pages and come back after", async ({ page }) => {
  const c = uniqueCustomer();
  await fetch(`${API}/auth/register`, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ full_name: c.name, email: c.email, password: c.password }) });
  await page.goto("/account/orders");
  await expect(page).toHaveURL(/\/login\?next=%2Faccount%2Forders/);
  await page.getByLabel("Email").fill(c.email);
  await page.getByLabel("Password", { exact: true }).fill(c.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/account\/orders$/);
});
