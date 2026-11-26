import { expect, test } from "@playwright/test";
import { registerCustomer, signIn, uniqueCustomer } from "./helpers.mjs";

test.describe("Customer account", () => {
  test("register → session survives reload → addresses → password change → sign in again", async ({ page }) => {
    const c = uniqueCustomer();
    await registerCustomer(page, c);
    await expect(page.getByRole("heading", { name: "Hi, Meera" })).toBeVisible();
    await expect(page.getByText(c.email)).toBeVisible();

    // Access token is memory-only; a reload must restore the session from the httpOnly refresh cookie.
    await page.reload();
    await expect(page.getByRole("heading", { name: "Hi, Meera" })).toBeVisible();
    const storage = await page.evaluate(() => JSON.stringify(localStorage) + JSON.stringify(sessionStorage));
    expect(storage).not.toContain("eyJ"); // no JWT in web storage
    expect(await page.evaluate(() => document.cookie)).not.toContain("refresh_token"); // httpOnly

    // ---- addresses: empty state → create → second → set default → edit → delete
    await page.getByRole("link", { name: "Addresses", exact: true }).click();
    await expect(page.getByText("No saved addresses")).toBeVisible();
    await page.getByRole("button", { name: "Add address" }).first().click();

    // client-side validation
    await page.getByRole("button", { name: "Save address" }).click();
    await expect(page.getByText("Select a state")).toBeVisible();

    await page.getByLabel("Full name").fill("Meera Iyer");
    await page.getByLabel("Mobile number").fill("9876501234");
    await page.getByLabel("House / flat, street").fill("Flat 4B, 7th Cross, Indiranagar");
    await page.getByLabel("City").fill("Bengaluru");
    await page.getByLabel("PIN code").fill("560038");
    await page.getByLabel("State").selectOption("29");
    await page.getByRole("button", { name: "Save address" }).click();
    await expect(page.getByText("Address saved")).toBeVisible();
    const list = page.getByTestId("address-list");
    await expect(list.getByText("Default", { exact: true })).toBeVisible(); // first address is default

    await page.getByRole("button", { name: "Add address" }).click();
    await page.getByLabel("Label").fill("Office");
    await page.getByLabel("Full name").fill("Meera Iyer");
    await page.getByLabel("Mobile number").fill("9876501234");
    await page.getByLabel("House / flat, street").fill("WeWork, Koramangala");
    await page.getByLabel("City").fill("Bengaluru");
    await page.getByLabel("PIN code").fill("560095");
    await page.getByLabel("State").selectOption("29");
    await page.getByRole("button", { name: "Save address" }).click();
    await expect(list.locator("li")).toHaveCount(2);

    const office = list.locator("li", { hasText: "Office" });
    await office.getByRole("button", { name: "Set default" }).click();
    await expect(office.getByText("Default", { exact: true })).toBeVisible();
    await expect(list.getByText("Default", { exact: true })).toHaveCount(1);

    await office.getByRole("button", { name: "Edit" }).click();
    await page.getByLabel("City").fill("Bangalore Urban");
    await page.getByRole("button", { name: "Update address" }).click();
    await expect(list.getByText(/Bangalore Urban, Karnataka – 560095/)).toBeVisible();

    const home = list.locator("li", { hasText: "Indiranagar" });
    await home.getByRole("button", { name: "Delete" }).click();
    await expect(page.getByRole("alertdialog")).toBeVisible();
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete" }).click();
    await expect(list.locator("li")).toHaveCount(1);

    // ---- change password
    await page.getByRole("link", { name: "Password & security" }).click();
    await page.getByLabel("Current password").fill("WrongPass1");
    await page.getByLabel("New password", { exact: true }).fill("Shopper456");
    await page.getByLabel("Confirm new password").fill("Shopper456");
    await page.getByRole("button", { name: "Update password" }).click();
    await expect(page.getByText("Current password is incorrect")).toBeVisible();

    await page.getByLabel("Current password").fill(c.password);
    await page.getByRole("button", { name: "Update password" }).click();
    await expect(page.getByText(/Password changed/)).toBeVisible();

    // ---- sign out, old password fails, new password works
    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await expect(page).toHaveURL(/\/login/);
    await signIn(page, { email: c.email, password: c.password });
    await expect(page.getByText("Invalid email or password")).toBeVisible();
    await signIn(page, { email: c.email, password: "Shopper456" });
    await expect(page).toHaveURL(/\/account$/);
  });

  test("register form validation and duplicate email", async ({ page }) => {
    await page.goto("/register");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("Name is required")).toBeVisible();
    await expect(page.getByText("Email is required")).toBeVisible();
    await expect(page.getByText("Password is required")).toBeVisible();

    await page.getByLabel("Password", { exact: true }).fill("abcdefgh");
    await page.getByLabel("Confirm password").fill("different1");
    await page.getByLabel("Mobile number (optional)").fill("12345");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("Use at least one letter and one number")).toBeVisible();
    await expect(page.getByText("Passwords do not match")).toBeVisible();
    await expect(page.getByText("Enter a valid 10-digit mobile number")).toBeVisible();

    // server-side duplicate check surfaces on the email field
    const c = uniqueCustomer();
    await registerCustomer(page, c);
    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await expect(page).toHaveURL(/\/login/); // sign-out finished (session revoked) before opening /register
    await page.goto("/register");
    await page.getByLabel("Full name").fill("Someone Else");
    await page.getByLabel("Email").fill(c.email.toUpperCase());
    await page.getByLabel("Password", { exact: true }).fill("Another123");
    await page.getByLabel("Confirm password").fill("Another123");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("An account with this email already exists")).toBeVisible();
  });

  test("route guards: anonymous and customer users are kept out of protected areas", async ({ page }) => {
    await page.goto("/account/addresses");
    await expect(page).toHaveURL(/\/login\?next=%2Faccount%2Faddresses/);

    const c = uniqueCustomer();
    await page.getByRole("link", { name: "Create an account" }).click();
    await page.getByLabel("Full name").fill(c.name);
    await page.getByLabel("Email").fill(c.email);
    await page.getByLabel("Password", { exact: true }).fill(c.password);
    await page.getByLabel("Confirm password").fill(c.password);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/account\/addresses$/); // returned to where they were going

    await page.goto("/admin");
    await expect(page).toHaveURL(/\/account$/); // customers can't reach admin

    // open-redirect protection
    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await expect(page).toHaveURL(/\/login/);
    await page.goto("/login?next=//evil.example");
    await page.getByLabel("Email").fill(c.email);
    await page.getByLabel("Password", { exact: true }).fill(c.password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/localhost:\d+\/account$/);
  });
});
