import { expect, test } from "@playwright/test";
import { ADMIN, SUPER_ADMIN, apiAs, signIn } from "./helpers.mjs";

const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toUpperCase();

async function seedProducts(id) {
  const api = await apiAs(SUPER_ADMIN);
  const cat = await api.post("/admin/categories", { name: `Pantry ${id}` });
  const ghee = await api.post("/admin/products", {
    name: `Ghee ${id}`, category_id: cat.id, hsn_code: "0405", gst_rate: "5", price_includes_gst: true, unit: "pcs", status: "active",
    variants: [{ sku: `GH-${id}`, sale_value: "250", mrp: "275", purchase_cost: "200", opening_stock: "20" }],
  });
  const bisc = await api.post("/admin/products", {
    name: `Biscuit ${id}`, category_id: cat.id, hsn_code: "1905", gst_rate: "18", price_includes_gst: true, unit: "pcs", status: "active",
    variants: [{ sku: `BI-${id}`, sale_value: "30", mrp: "35", purchase_cost: "20", opening_stock: "0" }],
  });
  return { ghee, bisc };
}

test.describe("Phase 4 · Purchasing & inventory", () => {
  test("supplier → PO with IGST → receive (draft, confirm) → pay → return → close → adjust → ledger", async ({ page }) => {
    const id = uid();
    await seedProducts(id);
    await signIn(page, SUPER_ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await expect(page.getByTestId("stock-alert")).toBeVisible();   // the out-of-stock biscuit raises the dashboard alert

    // supplier in Maharashtra → inter-state (company is in Karnataka)
    await page.getByRole("link", { name: "Suppliers" }).click();
    await page.getByRole("button", { name: "Add supplier" }).first().click();
    const d = page.getByRole("dialog");
    await d.getByLabel("Supplier name").fill(`Western Traders ${id}`);
    await d.getByLabel("State").selectOption("27");
    await d.getByLabel("Phone").fill("9822012345");
    await d.getByRole("button", { name: "Add supplier" }).click();
    await expect(page.getByText(/^Supplier SUP-\d+ added/)).toBeVisible();
    await expect(page.getByRole("heading", { name: `Western Traders ${id}` })).toBeVisible();

    // purchase order from the supplier page (supplier pre-selected)
    await page.getByRole("link", { name: "New purchase order" }).click();
    const form = page.getByRole("form", { name: "Purchase order form" });
    await expect(form.getByLabel("Supplier", { exact: true })).toHaveValue(/\d+/);
    const picker = form.getByRole("combobox", { name: "Add product to order" });
    await picker.fill(`Ghee ${id}`);
    await page.getByRole("option", { name: new RegExp(`Ghee ${id}`) }).click();
    await picker.fill(`Biscuit ${id}`);
    await page.getByRole("option", { name: new RegExp(`Biscuit ${id}`) }).click();
    await form.getByLabel(`Quantity for GH-${id}`).fill("10");
    await form.getByLabel(`Unit cost for GH-${id}`).fill("200");
    await form.getByLabel(`Discount for GH-${id}`).fill("100");
    await form.getByLabel(`Quantity for BI-${id}`).fill("3");
    await form.getByLabel(`Unit cost for BI-${id}`).fill("99.99");
    const totals = form.getByTestId("po-totals");
    await expect(totals).toContainText("IGST");
    await expect(totals).toContainText("₹148.99");
    await expect(form.getByTestId("po-total")).toHaveText("₹2,348.96");
    await form.getByRole("button", { name: "Create draft" }).click();
    await expect(page.getByText(/^Draft PO\/.+ created/)).toBeVisible();
    await expect(page).toHaveURL(/\/admin\/purchases\/\d+$/);

    await page.getByRole("button", { name: "Place order" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Place order" }).click();
    await expect(page.getByText("Order placed")).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Ordered");

    // receive 4 ghee as a draft first: nothing changes until confirmed
    await page.getByRole("button", { name: "Receive goods" }).click();
    const rd = page.getByRole("dialog");
    await rd.getByLabel(`Quantity received for GH-${id}`).fill("4");
    await rd.getByLabel(`Quantity received for BI-${id}`).fill("0");
    await rd.getByLabel("Supplier invoice no.").fill(`INV-${id}`);
    await rd.getByRole("button", { name: "Save as draft" }).click();
    await expect(page.getByText(/^GRN\/.+ saved as draft/)).toBeVisible();
    await expect(page.getByTestId("received-value")).toHaveText("₹0.00");
    await page.getByRole("button", { name: "Confirm", exact: true }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Confirm & add to stock" }).click();
    await expect(page.getByText("Receipt confirmed. Stock updated.")).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Partly received");
    // 4 × 190 (net of discount) = 760 + 5 % = 798
    await expect(page.getByTestId("received-value")).toHaveText("₹798.00");
    await expect(page.getByTestId("outstanding")).toHaveText("₹798.00");

    // payment: UPI needs a reference
    await page.getByRole("button", { name: "Record payment" }).click();
    const pd = page.getByRole("dialog");
    await pd.getByLabel("Amount (₹)").fill("500");
    await pd.getByLabel("Mode").selectOption("upi");
    await pd.getByRole("button", { name: "Record payment" }).click();
    await expect(pd.getByText("Required for this payment mode")).toBeVisible();
    await pd.getByLabel("Reference / UTR").fill(`UTR${id}`);
    await pd.getByRole("button", { name: "Record payment" }).click();
    await expect(page.getByText(/^Payment PAY\/.+ of ₹500.00 recorded/)).toBeVisible();
    await expect(page.getByTestId("outstanding")).toHaveText("₹298.00");
    await expect(page.getByText("Part paid")).toBeVisible();

    // return 1 damaged ghee: 190 + 5 % = 199.50 off the balance
    await page.getByRole("button", { name: "Return goods" }).click();
    const xd = page.getByRole("dialog");
    await xd.getByLabel(`Return quantity for GH-${id}`).fill("1");
    await xd.getByLabel("Reason").fill("Damaged seal");
    await xd.getByRole("button", { name: "Record return" }).click();
    await expect(page.getByText(/^PRN\/.+ recorded/)).toBeVisible();
    await expect(page.getByTestId("outstanding")).toHaveText("₹98.50");

    // close the rest of the order
    await page.getByRole("button", { name: "Close order" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Close order" }).click();
    await expect(page.getByText("Order closed")).toBeVisible();
    await expect(page.getByRole("button", { name: "Receive goods" })).toHaveCount(0);

    // inventory: 20 opening + 4 received − 1 returned = 23; then remove 3 damaged
    await page.getByRole("navigation", { name: "Dashboard" }).getByRole("link", { name: "Inventory" }).click();
    await page.getByLabel("Search product, SKU or barcode").fill(`GH-${id}`);
    const row = page.getByRole("row", { name: new RegExp(`GH-${id}`) });
    await expect(row).toContainText("23");
    await row.getByRole("button", { name: `Adjust stock for GH-${id}` }).click();
    const ad = page.getByRole("dialog");
    await ad.getByLabel("Quantity (pcs)").fill("30");
    await ad.getByRole("button", { name: "Save adjustment" }).click();
    await expect(page.getByText(/^Not enough stock/)).toBeVisible();
    await ad.getByLabel("Quantity (pcs)").fill("3");
    await ad.getByRole("button", { name: "Save adjustment" }).click();
    await expect(page.getByText(`Stock adjusted. GH-${id} now has 20 pcs.`)).toBeVisible();

    // ledger tells the whole story, newest first
    await row.getByRole("link", { name: `Stock history for GH-${id}` }).click();
    const ledger = page.getByRole("table", { name: "Stock ledger" });
    const rows = ledger.getByRole("row");
    await expect(rows).toHaveCount(5);   // header + 4 movements
    await expect(rows.nth(1)).toContainText("Adjustment (out)");
    await expect(rows.nth(1)).toContainText("-3");
    await expect(rows.nth(2)).toContainText("Return to supplier");
    await expect(rows.nth(3)).toContainText("Purchase receipt");
    await expect(rows.nth(3)).toContainText("+4");
    await expect(rows.nth(4)).toContainText("Opening stock");
  });

  test("Admin without cost permission sees stock levels but no valuation", async ({ page }) => {
    const id = uid();
    await seedProducts(id);
    await signIn(page, ADMIN);
    await expect(page).toHaveURL(/\/admin$/);
    await page.getByRole("navigation", { name: "Dashboard" }).getByRole("link", { name: "Inventory" }).click();
    const summary = page.getByTestId("inventory-summary");
    await expect(summary).toContainText("Units on hand");
    await expect(summary).not.toContainText("Stock value");
    await page.getByLabel("Search product, SKU or barcode").fill(`GH-${id}`);
    await expect(page.getByRole("row", { name: new RegExp(`GH-${id}`) })).toContainText("20");
    await expect(page.getByRole("columnheader", { name: "Value" })).toHaveCount(0);
    // low/out filter via the summary card
    await page.getByLabel("Search product, SKU or barcode").fill(`BI-${id}`);
    await page.getByRole("button", { name: /Out of stock/ }).click();
    await expect(page.getByRole("row", { name: new RegExp(`BI-${id}`) })).toContainText("Out of stock");
  });
});
