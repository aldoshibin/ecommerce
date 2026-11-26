import { expect, test } from "@playwright/test";
import { ADMIN, SUPER_ADMIN, signIn } from "./helpers.mjs";

test.describe("Admin & Super Admin", () => {
  test("super admin edits admin role permissions and the admin sees the change", async ({ page, browser }) => {
    await signIn(page, SUPER_ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await expect(page.getByTestId("current-user-name")).toHaveText("Super Admin");
    await expect(page.getByText("Super Admin", { exact: true }).last()).toBeVisible();

    await page.getByRole("link", { name: "Roles & permissions" }).click();
    await expect(page.getByRole("heading", { name: "Roles & permissions" })).toBeVisible();
    const viewCost = page.getByRole("checkbox", { name: /purchase cost/i });
    await expect(viewCost).not.toBeChecked();
    await viewCost.check();
    await page.getByRole("button", { name: "Save permissions" }).click();
    await expect(page.getByText(/Admin permissions saved/)).toBeVisible();
    await page.reload();
    await expect(page.getByRole("checkbox", { name: /purchase cost/i })).toBeChecked();

    // Admin in a separate browser context sees the new permission on their dashboard
    const ctx = await browser.newContext();
    const adminPage = await ctx.newPage();
    await signIn(adminPage, ADMIN);
    await expect(adminPage).toHaveURL(/\/admin$/);
    await expect(adminPage.getByText("products.view_cost")).toBeVisible();
    await ctx.close();

    // revert
    await page.getByRole("checkbox", { name: /purchase cost/i }).uncheck();
    await page.getByRole("button", { name: "Save permissions" }).click();
    await expect(page.getByText(/Admin permissions saved/)).toBeVisible();
  });

  test("admin cannot see or open role management and is sent away from customer area", async ({ page }) => {
    await signIn(page, ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await expect(page.getByRole("link", { name: "Roles & permissions" })).toHaveCount(0);
    await expect(page.getByText("products.manage")).toBeVisible();

    await page.goto("/admin/roles");
    await expect(page).toHaveURL(/\/admin$/);
    await page.goto("/account");
    await expect(page).toHaveURL(/\/admin$/);
  });

  test("wrong password shows an error toast", async ({ page }) => {
    await signIn(page, { email: ADMIN.email, password: "nope-nope-1" });
    await expect(page.getByText("Invalid email or password")).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });
});
