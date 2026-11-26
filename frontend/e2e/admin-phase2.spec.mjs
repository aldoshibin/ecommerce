import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";
import { ADMIN, SUPER_ADMIN, registerCustomer, signIn, uniqueCustomer } from "./helpers.mjs";

const LOGO = path.join(path.dirname(fileURLToPath(import.meta.url)), "fixtures", "logo.png");
const uid = () => `${Date.now()}${Math.floor(Math.random() * 1000)}`;

async function asSuperAdmin(page) {
  await signIn(page, SUPER_ADMIN);
  await expect(page).toHaveURL(/\/admin$/);
}

test.describe("Phase 2 · Admin management", () => {
  test("staff lifecycle: add → search → edit → reset password → deactivate → reactivate → remove", async ({ page, browser }) => {
    const id = uid();
    const email = `staff.${id}@example.com`;
    await asSuperAdmin(page);
    await page.getByRole("link", { name: "Staff" }).click();
    await expect(page.getByRole("heading", { name: "Staff" })).toBeVisible();
    await expect(page.getByRole("row", { name: /Super Admin.*superadmin@example.com/ })).toBeVisible();

    // add, with client-side validation first
    await page.getByRole("button", { name: "Add staff member" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: "Add staff member" }).click();
    await expect(dialog.getByText("Name is required")).toBeVisible();
    await dialog.getByLabel("Full name").fill("Rohit Verma");
    await dialog.getByLabel("Email").fill(email);
    await dialog.getByLabel("Temporary password").fill("Welcome123");
    await dialog.getByRole("button", { name: "Add staff member" }).click();
    await expect(page.getByText("Staff member added")).toBeVisible();

    // duplicate email surfaces on the field
    await page.getByRole("button", { name: "Add staff member" }).click();
    await dialog.getByLabel("Full name").fill("Copy Cat");
    await dialog.getByLabel("Email").fill(email);
    await dialog.getByLabel("Temporary password").fill("Welcome123");
    await dialog.getByRole("button", { name: "Add staff member" }).click();
    await expect(dialog.getByText("An account with this email already exists")).toBeVisible();
    await dialog.getByRole("button", { name: "Cancel" }).click();

    // search narrows the table
    await page.getByLabel("Search name, email or phone").fill(email);
    const row = page.getByRole("row", { name: new RegExp(email) });
    await expect(row).toBeVisible();
    await expect(page.getByTestId("table-summary")).toContainText("of 1");

    // edit name
    await row.getByRole("button", { name: /^Edit/ }).click();
    await dialog.getByLabel("Full name").fill("Rohit V. Verma");
    await dialog.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Staff member updated")).toBeVisible();
    await expect(page.getByRole("row", { name: /Rohit V\. Verma/ })).toBeVisible();

    // reset password, then the new admin can sign in with it
    await page.getByRole("button", { name: "Reset password for Rohit V. Verma" }).click();
    await dialog.getByLabel("New password").fill("Changed123");
    await dialog.getByRole("button", { name: "Reset password" }).click();
    await expect(page.getByText(/Password reset for Rohit/)).toBeVisible();

    const ctx = await browser.newContext();
    const staffPage = await ctx.newPage();
    await signIn(staffPage, { email, password: "Changed123" });
    await expect(staffPage).toHaveURL(/\/admin$/);

    // deactivate → their open session is cut off
    await page.getByRole("button", { name: "Deactivate Rohit V. Verma" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Deactivate" }).click();
    await expect(page.getByText("Rohit V. Verma is now inactive")).toBeVisible();
    await expect(page.getByRole("row", { name: /Rohit V\. Verma/ }).getByText("Inactive")).toBeVisible();
    await staffPage.reload();
    await expect(staffPage).toHaveURL(/\/login/);
    await signIn(staffPage, { email, password: "Changed123" });
    await expect(staffPage.getByText("This account has been deactivated")).toBeVisible();

    await page.getByRole("button", { name: "Activate Rohit V. Verma" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Activate" }).click();
    await expect(page.getByText("Rohit V. Verma is now active")).toBeVisible();
    await signIn(staffPage, { email, password: "Changed123" });
    await expect(staffPage).toHaveURL(/\/admin$/);
    await ctx.close();

    // own row can't be deactivated or deleted
    await page.getByLabel("Search name, email or phone").fill("superadmin@example.com");
    await expect(page.getByRole("button", { name: "Deactivate Super Admin" })).toBeDisabled();
    await expect(page.getByRole("button", { name: "Delete Super Admin" })).toBeDisabled();

    // remove
    await page.getByLabel("Search name, email or phone").fill(email);
    await page.getByRole("button", { name: "Delete Rohit V. Verma" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Remove" }).click();
    await expect(page.getByText("Rohit V. Verma was removed")).toBeVisible();
    await expect(page.getByText("No matches")).toBeVisible();
  });

  test("customer management: search, detail, deactivate with reason (signs them out), reactivate", async ({ page, browser }) => {
    const c = uniqueCustomer();
    const ctx = await browser.newContext();
    const shopper = await ctx.newPage();
    await registerCustomer(shopper, c);

    await asSuperAdmin(page);
    await page.getByRole("link", { name: "Customers", exact: true }).click();
    await page.getByLabel("Search name, email or mobile").fill(c.email);
    await expect(page.getByTestId("table-summary")).toContainText("of 1");
    await page.getByRole("row", { name: new RegExp(c.email) }).click();
    await expect(page).toHaveURL(/\/admin\/customers\/\d+$/);
    await expect(page.getByRole("heading", { name: c.name })).toBeVisible();
    await expect(page.getByText("No saved addresses.")).toBeVisible();

    await page.getByRole("button", { name: "Deactivate" }).click();
    await page.getByLabel("Reason (kept in the audit log)").fill("Suspicious orders");
    await page.getByRole("alertdialog").getByRole("button", { name: "Deactivate" }).click();
    await expect(page.getByText("Customer deactivated and signed out")).toBeVisible();
    await expect(page.getByText("Inactive", { exact: true }).first()).toBeVisible();

    await shopper.reload();
    await expect(shopper).toHaveURL(/\/login/);

    await page.getByRole("button", { name: "Reactivate" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Reactivate" }).click();
    await expect(page.getByText("Customer reactivated")).toBeVisible();
    await signIn(shopper, c);
    await expect(shopper).toHaveURL(/\/account$/);
    await ctx.close();

    // the reason is in the audit log, expandable
    await page.getByRole("link", { name: "Audit log" }).click();
    await page.getByLabel("Action").selectOption("customer.deactivated");
    const logRow = page.getByRole("row", { name: /customer\.deactivated/ }).first();
    await logRow.click();
    await expect(page.getByText('"Suspicious orders"').first()).toBeVisible();
  });

  test("settings: validation, GSTIN, logo upload, toggles, and registration rules take effect", async ({ page, browser }) => {
    await asSuperAdmin(page);
    await page.getByRole("link", { name: "Settings" }).click();
    const company = page.getByRole("form", { name: "Company information" });

    // invalid GSTIN → server error shown on the field, nothing saved
    await company.getByLabel("GSTIN").fill("29AAGCB7383J1Z5");
    await company.getByRole("button", { name: "Save company information" }).click();
    await expect(company.getByText(/check digit/)).toBeVisible();

    // GSTIN from another state than the registered one
    await company.getByLabel("GSTIN").fill("27AAPFU0939F1ZV");
    await company.getByRole("button", { name: "Save company information" }).click();
    await expect(company.getByText(/starts with 27 but the registered state code is 29/)).toBeVisible();

    await company.getByLabel("GSTIN").fill("29aagcb7383j1z4");
    await company.getByLabel("Store / trade name").fill("Fresh Basket");
    await company.getByRole("button", { name: "Save company information" }).click();
    await expect(page.getByText("Company information saved")).toBeVisible();
    await page.reload();
    await expect(page.getByRole("form", { name: "Company information" }).getByLabel("GSTIN")).toHaveValue("29AAGCB7383J1Z4");

    // logo upload shows a preview served by the API
    await page.locator("#logo-input").setInputFiles(LOGO);
    await expect(page.getByText("Logo updated")).toBeVisible();
    await expect(page.getByTestId("logo-preview")).toBeVisible();
    const naturalWidth = await page.getByTestId("logo-preview").evaluate((img) => img.naturalWidth);
    expect(naturalWidth).toBeGreaterThan(0);
    await page.getByRole("button", { name: "Remove" }).click();
    await expect(page.getByText("Logo removed")).toBeVisible();

    // numeric range validation in another section
    await page.getByRole("button", { name: "Membership popup" }).click();
    const popup = page.getByRole("form", { name: "Membership popup" });
    await popup.getByLabel("Expiry reminder (days before)").fill("400");
    await popup.getByRole("button", { name: "Save membership popup" }).click();
    await expect(popup.getByText(/at most 90/)).toBeVisible();
    await popup.getByRole("button", { name: "Discard changes" }).click();

    // registration rules affect the public sign-up page
    await page.getByRole("button", { name: "Customer registration" }).click();
    const reg = page.getByRole("form", { name: "Customer registration" });
    await reg.getByRole("switch", { name: "Mobile number is mandatory" }).click();
    await reg.getByRole("button", { name: "Save customer registration" }).click();
    await expect(page.getByText("Customer registration saved")).toBeVisible();

    const ctx = await browser.newContext();
    const visitor = await ctx.newPage();
    try {
      await visitor.goto("/register");
      await expect(visitor.getByLabel("Mobile number", { exact: true })).toBeVisible();
      await visitor.getByLabel("Full name").fill("No Phone");
      await visitor.getByLabel("Email").fill(`nophone.${uid()}@example.com`);
      await visitor.getByLabel("Password", { exact: true }).fill("Shopper123");
      await visitor.getByLabel("Confirm password").fill("Shopper123");
      await visitor.getByRole("button", { name: "Create account" }).click();
      await expect(visitor.getByText("Mobile number is required")).toBeVisible();

      await reg.getByRole("switch", { name: "Allow new customer sign-ups" }).click();
      await reg.getByRole("button", { name: "Save customer registration" }).click();
      await expect(page.getByText("Customer registration saved").last()).toBeVisible();
      await visitor.reload();
      await expect(visitor.getByRole("heading", { name: "Sign-ups are paused" })).toBeVisible();
    } finally {
      // restore defaults so the suite can be re-run
      await page.reload();
      await page.getByRole("button", { name: "Customer registration" }).click();
      const r = page.getByRole("form", { name: "Customer registration" });
      for (const name of ["Allow new customer sign-ups", "Mobile number is mandatory"]) {
        const sw = r.getByRole("switch", { name });
        const want = name.startsWith("Allow") ? "true" : "false";
        if ((await sw.getAttribute("aria-checked")) !== want) await sw.click();
      }
      if (await r.getByRole("button", { name: "Save customer registration" }).isEnabled()) {
        await r.getByRole("button", { name: "Save customer registration" }).click();
        await expect(page.getByText("Customer registration saved")).toBeVisible();
      }
      await ctx.close();
    }

    // every change was audited, with before/after values
    await page.getByRole("link", { name: "Audit log" }).click();
    await page.getByLabel("Action").selectOption("settings.");
    await page.getByRole("row", { name: /settings\.updated/ }).first().click();
    await expect(page.getByRole("columnheader", { name: "Before" })).toBeVisible();
  });

  test("an Admin only sees the sections their permissions allow", async ({ page }) => {
    await signIn(page, ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await expect(page.getByRole("link", { name: "Customers", exact: true })).toBeVisible();
    for (const name of ["Staff", "Settings", "Audit log", "Roles & permissions"]) {
      await expect(page.getByRole("link", { name, exact: true })).toHaveCount(0);
    }
    await page.goto("/admin/settings");
    await expect(page.getByText("You don't have access to this page")).toBeVisible();
    await page.goto("/admin/staff");
    await expect(page.getByText("You don't have access to this page")).toBeVisible();
    await page.goto("/admin/customers");
    await expect(page.getByRole("heading", { name: "Customers" })).toBeVisible();
  });
});
