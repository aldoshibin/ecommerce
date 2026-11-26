import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";
import { ADMIN, SUPER_ADMIN, signIn } from "./helpers.mjs";

const FIX = path.join(path.dirname(fileURLToPath(import.meta.url)), "fixtures");
const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`.toUpperCase();

async function superAdmin(page) {
  await signIn(page, SUPER_ADMIN);
  await expect(page).toHaveURL(/\/admin$/);
}

/** Creates "Dairy-<id>" with default GST 5% / HSN 0405, a "Ghee" subcategory and a brand. */
async function setupTaxonomy(page, id) {
  await page.getByRole("link", { name: "Categories" }).click();
  await page.getByRole("button", { name: "Add category" }).first().click();
  const d = page.getByRole("dialog");
  await d.getByLabel("Name").fill(`Dairy ${id}`);
  await d.getByLabel("Default GST rate").selectOption("5");
  await d.getByLabel("Default HSN code").fill("0405");
  await d.getByRole("button", { name: "Add" }).click();
  await expect(page.getByText("Category added")).toBeVisible();

  await page.getByRole("button", { name: `Add subcategory to Dairy ${id}` }).click();
  await d.getByLabel("Name").fill(`Ghee ${id}`);
  await d.getByRole("button", { name: "Add" }).click();
  await expect(page.getByText(`Ghee ${id}`)).toBeVisible();

  await page.getByRole("link", { name: "Brands" }).click();
  await page.getByRole("button", { name: "Add brand" }).click();
  await d.getByLabel("Name").fill(`Gokul ${id}`);
  await d.getByRole("button", { name: "Add brand" }).click();
  await expect(page.getByText("Brand added")).toBeVisible();
}

test.describe("Phase 3 · Catalogue", () => {
  test("create a product with live server-side pricing, images, price change history", async ({ page }) => {
    const id = uid();
    await superAdmin(page);
    await setupTaxonomy(page, id);

    await page.getByRole("link", { name: "Products", exact: true }).click();
    await page.getByRole("link", { name: "Add product" }).first().click();
    const form = page.getByRole("form", { name: "Product form" });

    // empty submit → client validation
    await form.getByRole("button", { name: "Create product" }).click();
    await expect(form.getByText("Name is required")).toBeVisible();
    await expect(form.getByText("Choose a category")).toBeVisible();

    await form.getByLabel("Product name").fill(`Desi Ghee ${id}`);
    await form.getByLabel("Category", { exact: true }).selectOption({ label: `Dairy ${id}` });
    // category defaults pre-fill tax fields
    await expect(form.getByLabel("GST rate")).toHaveValue("5");
    await expect(form.getByLabel("HSN code")).toHaveValue("0405");
    await form.getByLabel("Subcategory").selectOption({ label: `Ghee ${id}` });
    await form.getByLabel("Brand").selectOption({ label: `Gokul ${id}` });
    await form.getByLabel("SKU").fill(`GHEE-${id}`);
    await form.getByLabel("MRP (₹)").fill("275");
    await form.getByLabel("Sale value (₹)").fill("250");
    await form.getByLabel("Purchase cost (₹)").fill("200");
    await form.getByLabel("Opening stock (pcs)").fill("20");

    // the breakdown comes from the API
    const preview = form.getByTestId("price-preview");
    await expect(preview.getByTestId("customer-pays")).toHaveText("₹250.00");
    await expect(preview).toContainText("₹11.90");           // GST inside the price
    await expect(preview.getByTestId("margin")).toContainText("₹38.10");

    // switching to GST-exclusive at a price that would cross MRP shows a warning
    await form.getByRole("switch", { name: "Prices include GST" }).click();
    await form.getByLabel("Sale value (₹)").fill("270");
    await expect(preview).toContainText("above the MRP");
    await form.getByRole("button", { name: "Create product" }).click();
    await expect(form.getByText(/above the MRP of ₹275.00/).first()).toBeVisible();   // server refused

    await form.getByRole("switch", { name: "Prices include GST" }).click();
    await form.getByLabel("Sale value (₹)").fill("250");
    await form.getByLabel("Status").selectOption("active");
    await form.getByRole("button", { name: "Create product" }).click();
    await expect(page.getByText("Product created")).toBeVisible();
    await expect(page).toHaveURL(/\/admin\/products\/\d+$/);
    await expect(page.getByRole("heading", { name: `Desi Ghee ${id}` })).toBeVisible();
    await expect(page.getByText("In stock · 20 pcs")).toBeVisible();

    // images: upload two, make the second the main one, delete the first
    await page.locator("#product-images-input").setInputFiles([path.join(FIX, "product.png"), path.join(FIX, "product2.png")]);
    await expect(page.getByText("2 images uploaded")).toBeVisible();
    const grid = page.getByTestId("image-grid");
    await expect(grid.locator("li")).toHaveCount(2);
    await page.getByRole("button", { name: "Make image 2 the main image" }).click();
    await expect(page.getByText("Main image updated")).toBeVisible();
    await expect(grid.locator("li").nth(1).getByText("Main")).toBeVisible();
    await page.getByRole("button", { name: "Delete image 1" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete" }).click();
    await expect(grid.locator("li")).toHaveCount(1);
    await expect(grid.getByText("Main")).toBeVisible();

    // price change → history gets a new current row, MRP untouched
    const edit = page.getByRole("form", { name: "Product form" });
    await edit.getByLabel("Sale value (₹)").fill("240");
    await edit.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Product saved")).toBeVisible();
    const history = page.getByRole("table", { name: "Price history" });
    await expect(history.getByRole("row")).toHaveCount(3);   // header + 2
    await expect(history.getByRole("row").nth(1)).toContainText("₹240.00");
    await expect(history.getByRole("row").nth(1)).toContainText("Current");
    await expect(history.getByRole("row").nth(1)).toContainText("₹275.00");

    // it shows in the list with its thumbnail and can be found by SKU
    await page.getByRole("navigation", { name: "Dashboard" }).getByRole("link", { name: "Products", exact: true }).click();
    await page.getByLabel("Search name, SKU, barcode or HSN").fill(`ghee-${id}`);
    const row = page.getByRole("row", { name: new RegExp(`Desi Ghee ${id}`) });
    await expect(row).toContainText("₹240.00");
    await expect(row).toContainText("₹275.00");
    await expect(row.locator("img")).toBeVisible();

    // a category with products can't be deleted
    await page.getByRole("link", { name: "Categories" }).click();
    await page.getByRole("button", { name: `Delete Ghee ${id}` }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete" }).click();
    await expect(page.getByText(/still has products/)).toBeVisible();
  });

  test("product with variants: create, add, edit price, delete", async ({ page }) => {
    const id = uid();
    await superAdmin(page);
    await setupTaxonomy(page, id);
    await page.getByRole("link", { name: "Products", exact: true }).click();
    await page.getByRole("link", { name: "Add product" }).first().click();
    const form = page.getByRole("form", { name: "Product form" });
    await form.getByLabel("Product name").fill(`Paneer ${id}`);
    await form.getByLabel("Category", { exact: true }).selectOption({ label: `Dairy ${id}` });
    await form.getByRole("switch", { name: "Has variants" }).click();

    await form.getByLabel("Attribute 1 name").first().fill("weight");
    await form.getByLabel("Attribute 1 value").first().fill("200 g");
    await form.locator("#v0_sku").fill(`PAN-200-${id}`);
    await form.locator("#v0_mrp").fill("95");
    await form.locator("#v0_sale").fill("90");
    await form.getByRole("button", { name: "Add another variant" }).click();
    await form.getByLabel("Attribute 1 name").nth(1).fill("weight");
    await form.getByLabel("Attribute 1 value").nth(1).fill("1 kg");
    await form.locator("#v1_sku").fill(`PAN-1K-${id}`);
    await form.locator("#v1_mrp").fill("440");
    await form.locator("#v1_sale").fill("420");
    await form.locator("#v1_stock").fill("8");
    await form.getByRole("button", { name: "Create product" }).click();
    await expect(page).toHaveURL(/\/admin\/products\/\d+$/);

    const variants = page.getByRole("table", { name: "Variants" });
    await expect(variants.getByRole("row")).toHaveCount(3);
    await page.getByRole("button", { name: "Add variant" }).click();
    const d = page.getByRole("dialog");
    await d.getByLabel("Attribute 1 name").fill("weight");
    await d.getByLabel("Attribute 1 value").fill("500 g");
    await d.getByLabel("SKU").fill(`PAN-500-${id}`);
    await d.getByLabel("MRP (₹)").fill("225");
    await d.getByLabel("Sale value (₹)").fill("215");
    await d.getByRole("button", { name: "Add variant" }).click();
    await expect(page.getByText("Variant added")).toBeVisible();
    await expect(variants.getByRole("row")).toHaveCount(4);

    // duplicate attributes are rejected by the server and shown in the dialog
    await page.getByRole("button", { name: "Add variant" }).click();
    await d.getByLabel("Attribute 1 name").fill("weight");
    await d.getByLabel("Attribute 1 value").fill("500 g");
    await d.getByLabel("SKU").fill(`PAN-DUP-${id}`);
    await d.getByLabel("MRP (₹)").fill("225");
    await d.getByLabel("Sale value (₹)").fill("215");
    await d.getByRole("button", { name: "Add variant" }).click();
    await expect(d.getByText("Another variant already has these attributes")).toBeVisible();
    await d.getByRole("button", { name: "Cancel" }).click();

    await page.getByRole("button", { name: `Edit variant PAN-1K-${id}` }).click();
    await d.getByLabel("Sale value (₹)").fill("410");
    await d.getByLabel("Reason for price change (optional)").fill("Supplier price drop");
    await d.getByRole("button", { name: "Save variant" }).click();
    await expect(page.getByText("Variant updated")).toBeVisible();
    await expect(page.getByRole("table", { name: "Price history" })).toContainText("Supplier price drop");

    // a variant holding stock can't be deleted; an empty one can
    await page.getByRole("button", { name: `Delete variant PAN-1K-${id}` }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete" }).click();
    await expect(page.getByText(/still has stock/)).toBeVisible();
    await page.getByRole("alertdialog").getByRole("button", { name: "Cancel" }).click();
    await page.getByRole("button", { name: `Delete variant PAN-500-${id}` }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete" }).click();
    await expect(page.getByText("Variant deleted")).toBeVisible();
    await expect(variants.getByRole("row")).toHaveCount(3);
  });

  test("an Admin without cost permission never sees purchase cost or margin", async ({ page, browser }) => {
    const id = uid();
    await superAdmin(page);
    await setupTaxonomy(page, id);
    await page.getByRole("link", { name: "Products", exact: true }).click();
    await page.getByRole("link", { name: "Add product" }).first().click();
    const form = page.getByRole("form", { name: "Product form" });
    await form.getByLabel("Product name").fill(`Butter ${id}`);
    await form.getByLabel("Category", { exact: true }).selectOption({ label: `Dairy ${id}` });
    await form.getByLabel("SKU").fill(`BUT-${id}`);
    await form.getByLabel("MRP (₹)").fill("60");
    await form.getByLabel("Sale value (₹)").fill("58");
    await form.getByLabel("Purchase cost (₹)").fill("47.25");
    await form.getByRole("button", { name: "Create product" }).click();
    await expect(page).toHaveURL(/\/admin\/products\/\d+$/);
    const url = page.url();

    const ctx = await browser.newContext();
    const admin = await ctx.newPage();
    await signIn(admin, ADMIN);
    await expect(admin).toHaveURL(/\/admin$/);
    await admin.goto(url);
    await expect(admin.getByRole("heading", { name: `Butter ${id}` })).toBeVisible();
    await expect(admin.getByLabel("Purchase cost (₹)")).toHaveCount(0);
    await expect(admin.getByTestId("margin")).toHaveCount(0);
    await expect(admin.getByText("47.25")).toHaveCount(0);
    // they can still change the sale price
    await admin.getByLabel("Sale value (₹)").fill("57");
    await admin.getByRole("button", { name: "Save changes" }).click();
    await expect(admin.getByText("Product saved")).toBeVisible();
    await ctx.close();

    await page.reload();
    await expect(page.getByLabel("Purchase cost (₹)")).toHaveValue("47.25");   // cost kept through their edit
  });
});
