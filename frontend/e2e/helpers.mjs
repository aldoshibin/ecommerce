import { expect } from "@playwright/test";

export const SUPER_ADMIN = { email: "superadmin@example.com", password: "ChangeMe@123" };
export const ADMIN = { email: "e2e.admin@example.com", password: "AdminPass123" };

export function uniqueCustomer() {
  const id = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
  return {
    name: "Meera Iyer",
    email: `meera.${id}@example.com`,
    phone: `9${id.slice(-9)}`,
    password: "Shopper123",
  };
}

export async function registerCustomer(page, c) {
  await page.goto("/register");
  await page.getByLabel("Full name").fill(c.name);
  await page.getByLabel("Email").fill(c.email);
  await page.getByLabel("Mobile number (optional)").fill(c.phone);
  await page.getByLabel("Password", { exact: true }).fill(c.password);
  await page.getByLabel("Confirm password").fill(c.password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/account$/);
}

export async function signIn(page, { email, password }) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

const API = process.env.E2E_API_URL || "http://localhost:8000/api/v1";

/** Direct API access for fast test setup (the UI flows themselves are tested through the browser). */
export async function apiAs({ email, password }) {
  const r = await fetch(`${API}/auth/login`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
  if (!r.ok) throw new Error(`login failed: ${r.status}`);
  const { access_token } = await r.json();
  const call = async (method, path, body) => {
    const res = await fetch(`${API}${path}`, {
      method, headers: { "Content-Type": "application/json", Authorization: `Bearer ${access_token}` }, body: body ? JSON.stringify(body) : undefined,
    });
    const data = res.status === 204 ? null : await res.json();
    if (!res.ok) throw new Error(`${method} ${path} → ${res.status}: ${JSON.stringify(data)}`);
    return data;
  };
  return { get: (p) => call("GET", p), post: (p, b) => call("POST", p, b), patch: (p, b) => call("PATCH", p, b), put: (p, b) => call("PUT", p, b) };
}
